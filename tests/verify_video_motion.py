"""In-memory RGB kinematics checks. Optional local RBO sequence evaluation."""

import argparse
import csv
import hashlib
import io
import json
import sys
import tarfile
import tempfile
from pathlib import Path

import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from video_motion import analyze_motion

ANCHORS = {"base_roi": [0.13, 0.56, 0.77, 0.78], "moving_roi": [0.40, 0.27, 0.59, 0.52]}


def synthetic(kind, seed=19, metric=True, n=25, occlude=False, shake=1.0, cycles=1):
    """Two textured parts, moving camera/body, and an optional plane warp."""
    rng = np.random.default_rng(seed)
    body = np.zeros((300, 480), np.uint8)
    child = np.zeros_like(body)
    for img, x, y, w, h in [(body, 50, 167, 325, 70), (child, 194, 84, 83, 65)]:
        cv.rectangle(img, (x, y), (x + w, y + h), 80, -1)
        for _ in range(w * h // 88):
            pt = tuple(rng.integers([x + 3, y + 3], [x + w - 3, y + h - 3]))
            cv.circle(img, pt, int(rng.integers(1, 4)), int(rng.integers(110, 255)), -1)
    rows = []
    amounts = 1 - np.abs(np.linspace(-1, 1, n))
    if cycles > 1:
        amounts = 1 - np.abs(np.linspace(0, 2 * cycles, n) % 2 - 1)
    for i, a in enumerate(amounts):
        R = np.eye(3)
        if kind == "rotation":
            R[:2] = cv.getRotationMatrix2D((180, 116), a * 40, 1.0)
        if kind == "remote_hinge":
            R[:2] = cv.getRotationMatrix2D((10, 116), a * 12, 1.0)
        if kind in ("slide", "flex", "bad_return", "drift"):
            R[0, 2] = 48 * a
            if kind == "bad_return" and i > n // 2:
                R[1, 2] = a * -40 * (1 - a) * 3
            if kind == "drift" and i > n // 2:
                R[1, 2] = a * -8 * (1 - a)
            if kind == "flex":
                R[0, 0] += a * 0.094
                R[0, 2] -= a * 0.094 * 235
        if kind == "approach":
            R[:2] = cv.getRotationMatrix2D((100, 120), 0, 1 / (1 + 0.22 * a))
        part = cv.warpPerspective(child, R, (480, 300))
        img = cv.max(body, part)
        G = np.eye(3)
        if kind != "approach":
            G[:2] = cv.getRotationMatrix2D((240, 150), 5 * np.sin(i * 0.15), 1.0)
            G[0, 2] += 19 * np.sin(i * 0.17)
            G[1, 2] += 9 * np.sin(i * 0.25)
            if metric:
                G[2, :2] = [0.00012 * np.sin(i * 0.24), -0.00015 * np.sin(i * 0.08)]
            if shake != 1:
                G = np.eye(3) + shake * (G - np.eye(3))
        frame = cv.warpPerspective(img, G, (480, 300))
        if occlude and i == n // 2:
            frame[:] = 0
        H = np.diag([0.5, 0.5, 1.0]) @ np.linalg.inv(G)
        rows.append(
            {
                "image": cv.cvtColor(frame, cv.COLOR_GRAY2BGR),
                "frame": 2 * i,
                "time_s": i / 15,
                "bbox": [15, 25, 430, 248],
                "polygon": [[15, 25], [445, 25], [445, 273], [15, 273]],
                "H": H.tolist() if metric else None,
                "hull_px": [[2, 2], [477, 2], [477, 297], [2, 297]] if metric else None,
            }
        )
    return rows, amounts


def check(name, kind, expected, options=None, **params):
    samples, a = synthetic(kind, **params)
    result = analyze_motion(samples, options)
    json.dumps(result, allow_nan=False)
    c = next(iter(result["constraints"]), {})
    print(name, c, result.get("observed_frames"))
    assert c.get("type") == expected, result["warnings"]
    if not c:
        assert result["status"] == "insufficient"
        assert not any(s["value"] is not None for s in result["states"])
        return result
    assert result["status"] == "candidate" and c["physical_limits"] is None
    assert c["estimate_only"] and not c["independent_physical_validation"]
    assert result["scope"] == (
        "plane_motion_estimate" if params.get("metric", True) else "image_2d"
    )
    if expected in ("slide", "rotation"):
        assert c["fit_frames"] == 13 and c["check_frames"] == 12
        assert [s["frame"] for s in result["states"]] == [2 * i for i in range(25)]
        assert all(s["predicted_xy"] for s in result["states"])
        values = np.array([s["value"] for s in result["states"]])
        if kind == "slide":
            mm = params.get("metric", True)
            assert c["unit"] == ("mm" if mm else "px")
            truth = a * (24 if mm else 48)
            assert max(abs(values - truth)) < 0.5
            assert abs(c["observed_span"] - max(truth)) < 0.4
            assert abs(values[-1]) < 0.3
            assert abs(c["direction_xy"][1]) < 0.02
        if kind == "rotation":
            mm = params.get("metric", True)
            assert c["unit"] == "deg" and c["pivot_unit"] == ("mm" if mm else "px")
            assert (
                np.linalg.norm(
                    np.array(c["pivot_xy"]) - ([90, 58] if mm else [180, 116])
                )
                < 1.0
            )
            assert max(abs(values + 40 * a)) < 0.8
        if kind == "approach":
            raw = values / values[12]
            adjusted = np.array([s["adjusted_px_if_frontal"] for s in result["states"]])
            adjusted /= adjusted[12]
            assert np.mean(abs(adjusted - a)) < np.mean(abs(raw - a)) * 0.5
    return result


def projected_fixture(seed=3, tilt=0.68, scenario="rotation"):
    rng = np.random.default_rng(seed)
    origin = np.array([225.0, 150.0])
    stationary = np.full((310, 484), 58, np.uint8)
    for i in range(100):
        pt = tuple(rng.integers([9, 9], [475, 301]))
        if np.linalg.norm(pt - origin) > 180:
            cv.rectangle(
                stationary, pt, tuple(np.array(pt) + 5), int(rng.integers(120, 245)), -1
            )
    tile = np.zeros_like(stationary)
    for j in range(48):
        p = tuple(rng.integers([334, 139], [394, 161]))
        cv.circle(tile, p, int(rng.integers(2, 6)), int(rng.integers(100, 248)), -1)
    projected = np.diag([1.0, tilt])
    samples = []
    angle = np.linspace(0, 1, 87)
    angle = 93 * (1 - np.abs(2 * angle - 1))
    for i, v in enumerate(angle):
        R = cv.getRotationMatrix2D((0, 0), -v, 1.0)[:, :2]
        A = projected @ R @ np.linalg.inv(projected)
        if scenario == "translation":
            center = np.array([360.0, 150.0])
            B = np.column_stack((np.eye(2), origin + A @ (center - origin) - center))
        elif scenario == "slide":
            B = np.column_stack((np.eye(2), [-v, -v * 0.7]))
        else:
            B = np.column_stack((A, origin - A @ origin))
        if scenario == "suffix" and i >= 55:
            B[:, 2] += [10 * np.sin((i - 55) * 0.12), 0.0]
        layer = cv.warpAffine(tile, B, (484, 310))
        image = cv.max(layer, stationary)
        if scenario == "occlusion" and i == 51:
            image[:] = 0
        if scenario == "moving":
            image = np.roll(image, i // 4, axis=1)
        samples.append(
            {
                "image": cv.cvtColor(image, cv.COLOR_GRAY2BGR),
                "bbox": [0, 0, 484, 310],
                "frame": i,
                "time_s": i / 30,
            }
        )
    return samples, angle


def check_projected():
    opts = {"projected_arc_only": True}
    errors = []
    for tilt in (0.55, 0.68, 0.76, 0.85):
        for seed in (3, 55, 107):
            samples, target = projected_fixture(seed, tilt)
            r = analyze_motion(samples, opts)
            assert r["scope"] == "image_2d"
            c = r["constraints"][0]
            assert c["model"] == "projected_ellipse_phase" and c["unit"] == "deg"
            assert c["fit_p95"] <= 1.75 and c["check_p95"] <= 1.75
            assert "pivot_xy" not in c and not c["independent_physical_validation"]
            assert r["observed_frames"] == len(samples)
            errors.extend(np.abs([s["value"] - y for s, y in zip(r["states"], target)]))
    print(
        "Projected rotation",
        len(errors),
        "MAE P95 max (degrees)",
        np.round([np.mean(errors), np.percentile(errors, 95), max(errors)], 4),
    )
    assert max(errors) < 2
    for negative in ("slide", "translation", "suffix", "occlusion", "moving"):
        samples, _ = projected_fixture(scenario=negative)
        assert not analyze_motion(samples, opts)["constraints"], negative
    samples, _ = projected_fixture()
    assert not analyze_motion(samples[:32], opts)["constraints"]
    samples[1]["H"] = np.eye(3).tolist()
    assert not analyze_motion(samples, opts)["constraints"]


def sequence(kind, **options):
    frames, a = synthetic(kind, **options)
    for i, row in enumerate(frames):
        row.update(frame=155 + i, image=cv.cvtColor(row["image"], cv.COLOR_BGR2GRAY))
    return frames, a


def check_continuous():
    opts = {"continuous_only": True}
    trials = (
        (33, 123, 0.65, 1),
        (60, 99, 0.33, 1),
        (91, 37, 1.0, 1),
        (120, 772, 1.25, 1),
        (150, 902, 1.4, 1),
        (145, 276, 1.13, 2),
    )
    for kind, peak in (("slide", 24), ("rotation", -40)):
        errors, holdout = [], []
        for n, seed, shake, cycles in trials:
            rows, a = sequence(kind, n=n, seed=seed, shake=shake, cycles=cycles)
            result = analyze_motion(rows, opts)
            json.dumps(result, allow_nan=False)
            assert result["status"] == "candidate" and result["observed_frames"] == n
            assert result["scope"] == "plane_motion_estimate"
            assert len(result["constraints"]) == 1
            c = result["constraints"][0]
            assert c["baseline_frame"] == 155 and c["type"] == kind
            assert c["unit"] == ("mm" if kind == "slide" else "deg")
            assert c["fit_frames"] == n // 2 + 1
            assert c["check_frames"] == n - c["fit_frames"]
            assert c["peak_residual"] <= 0.2 and abs(c["end_offset"]) < 0.15
            turns = (n - 1) * np.arange(1, cycles * 2) / (cycles * 2)
            assert len(c["reversal_frames"]) == len(turns)
            assert np.max(abs(np.array(c["reversal_frames"]) - 155 - turns)) <= 1
            values = np.array([s["value"] for s in result["states"]])
            error = abs(values - peak * a)
            errors.extend(error)
            holdout.extend(error[c["fit_frames"] :])
            if kind == "rotation":
                assert np.linalg.norm(np.array(c["pivot_xy"]) - [90, 58]) < 0.5
            else:
                assert abs(c["direction_xy"][1]) < 0.01
        print(
            "Common baseline",
            kind,
            len(errors),
            "states",
            len(holdout),
            "held out",
            "MAE P95 max holdout_MAE",
            np.round(
                [
                    np.mean(errors),
                    np.percentile(errors, 95),
                    np.max(errors),
                    np.mean(holdout),
                ],
                5,
            ),
        )
        assert max(errors) < (0.10 if kind == "slide" else 0.3)
        rows, a = sequence(kind, n=95, seed=42, shake=0.8, metric=False)
        result = analyze_motion(rows, opts)
        c = result["constraints"][0]
        assert result["scope"] == "image_2d"
        assert c["unit"] == ("px" if kind == "slide" else "deg")
        values = np.array([s["value"] for s in result["states"]])
        assert max(abs(values - a * (48 if kind == "slide" else -40))) < 0.4

    def rejected(samples, **options):
        r = analyze_motion(samples, dict(opts, **options))
        assert not r["constraints"] and r["status"] == "insufficient", r["constraints"]
        assert all(s["value"] is None for s in r["states"])

    for kind in ("bad_return", "fixed", "flex", "approach"):
        rejected(sequence(kind, n=95, seed=42, shake=0.8, metric=False)[0])
    for kind in ("flex", "drift"):
        rejected(sequence(kind, n=77)[0])
    rejected(sequence("rotation", n=75, occlude=True)[0])
    rejected(projected_fixture()[0])
    samples, _ = sequence("slide", n=91)
    rejected(samples[:32])
    rejected(samples + samples)
    rejected(samples, **ANCHORS)
    rejected(samples[:45] + samples[46:])
    for change in (
        {"time_s": samples[44]["time_s"]},
        {"time_s": samples[44]["time_s"] + 0.36},
        {"hand_near": True},
        {"clipped": True},
        {"H": None},
        {"hull_px": None},
        {"H": np.zeros((3, 3))},
    ):
        rejected(samples[:45] + [dict(samples[45], **change)] + samples[46:])
    # No variation in the held-out suffix can corroborate a direction.
    rejected(
        [
            dict(s, image=samples[45]["image"], H=samples[45]["H"]) if i > 45 else s
            for i, s in enumerate(samples)
        ]
    )
    # The suffix must reject an abrupt jump along an otherwise valid slide axis.
    rejected(
        [
            dict(s, image=samples[i + 23]["image"], H=samples[i + 23]["H"])
            if i == 58
            else s
            for i, s in enumerate(samples)
        ]
    )


def check_motion_sweep():
    """Additional reproducible camera amplitudes, durations and textures."""
    rng = np.random.default_rng(47291)
    for kind, peak in (("slide", 24), ("rotation", -40)):
        errors, suffix, locations = [], [], []
        for _ in range(7):
            seed = int(rng.integers(4500, 9900))
            n = int(rng.integers(60, 151))
            shake = float(rng.uniform(0.35, 1.45))
            rows, a = sequence(kind, n=n, seed=seed, shake=shake)
            result = analyze_motion(rows, {"continuous_only": True})
            assert result["observed_frames"] == n and result["constraints"], (
                kind,
                seed,
                n,
            )
            model = result["constraints"][0]
            assert model["type"] == kind and result["scope"] == "plane_motion_estimate"
            error = abs(np.array([s["value"] for s in result["states"]]) - a * peak)
            errors.extend(error)
            suffix.extend(error[model["fit_frames"] :])
            if kind == "rotation":
                locations.append(np.linalg.norm(np.array(model["pivot_xy"]) - [90, 58]))
            else:
                locations.append(np.rad2deg(np.arcsin(abs(model["direction_xy"][1]))))
        print(
            "Camera sweep",
            kind,
            len(errors),
            "states",
            len(suffix),
            "checks",
            "MAE P95 max suffix_MAE axis_or_pivot_mean axis_or_pivot_max",
            np.round(
                [
                    np.mean(errors),
                    np.percentile(errors, 95),
                    max(errors),
                    np.mean(suffix),
                    np.mean(locations),
                    max(locations),
                ],
                5,
            ),
        )
        assert max(errors) < (0.10 if kind == "slide" else 0.3)
        assert max(locations) < 0.5


def clip_motion(samples, missing=None, blocked=None, options=None):
    import video_frames
    from video_source import Clip
    from video_twin import _motion

    base = video_frames.ROOT / "Motion"
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=base) as directory:
        root = Path(directory)
        clip = Clip(root / "take.mp4", 30)
        # Use a nonzero origin to catch accidental clip-relative frame numbers.
        first = 120
        rows = {}
        try:
            for j, sample in enumerate(samples):
                clip.add(sample["image"], sample["time_s"])
                if j != missing:
                    row = dict(sample, frame=first + j, hand_near=False)
                    if j == len(samples) // 2 and blocked:
                        row[blocked] = True
                    row.pop("image")
                    rows[first + j] = row
        finally:
            clip.close()
        segment = {"first": first, "last": first + len(samples) - 1, "clip": "take.mp4"}
        motion = _motion(segment, rows, root, options or {}, lambda: None)
        json.dumps(motion, allow_nan=False)
        return motion


def check_motion_export():
    samples, angle = projected_fixture()
    region = [[0, 0], [483, 0], [483, 309], [0, 309]]
    for row in samples:
        row["polygon"] = region
    result = clip_motion(samples)
    assert result["status"] == "candidate" and len(result["projected_arcs"]) == 1
    assert not result["windows"] and len(result["superseded_windows"]) == 3
    assert len(result["states"]) == len(samples) and len(result["constraints"]) == 1
    arc = result["projected_arcs"][0]
    assert arc["image_size"] == [484, 310] and arc["scope"] == "image_2d"
    assert arc["first"] == 120 and arc["last"] == 120 + len(samples) - 1
    assert [s["frame"] for s in arc["states"]] == list(range(120, 120 + len(samples)))
    assert arc["constraints"][0]["model"] == "projected_ellipse_phase"
    assert any(
        c.get("model") == "projected_ellipse_phase" for c in result["constraints"]
    )
    error = abs(np.array([s["value"] for s in arc["states"]]) - angle)
    print(
        "H.264 projection",
        len(error),
        "states, max error in degrees",
        round(max(error), 4),
    )
    assert max(error) < 2
    for args in (
        {"missing": 43},
        {"blocked": "hand_near"},
        {"blocked": "clipped"},
        {"options": {"motion": ANCHORS}},
    ):
        assert not clip_motion(samples, **args)["projected_arcs"]


def check_continuous_export():
    # Known plane maps are injected directly to isolate H.264 and resize geometry.
    for kind, metric, peak in (
        ("slide", True, 24),
        ("rotation", True, -40),
        ("slide", False, 64),
    ):
        samples, a = synthetic(kind, seed=115, n=73, metric=metric)
        for row in samples:
            row["image"] = cv.resize(row["image"], (960, 600))
            row["bbox"] = (np.array(row["bbox"]) * 2).tolist()
            row["polygon"] = (np.array(row["polygon"]) * 2).tolist()
            if metric:
                row["H"] = (
                    np.array(row["H"]) @ [[0.5, 0, -0.25], [0, 0.5, -0.25], [0, 0, 1]]
                ).tolist()
                row["hull_px"] = ((np.array(row["hull_px"]) + 0.5) * 2 - 0.5).tolist()
            else:
                row.pop("H")
        r = clip_motion(samples)
        assert len(r["windows"]) == 1 and not r["projected_arcs"]
        assert len(r["superseded_windows"]) == 3 and len(r["constraints"]) == 1
        assert r["windows"][0]["image_size"] == [640, 400]
        model = r["constraints"][0]
        assert model["baseline_frame"] == 120 and model["reversal_frames"] == [156]
        assert model["type"] == kind
        assert model["unit"] == (
            "deg" if kind == "rotation" else "mm" if metric else "px"
        )
        assert [s["frame"] for s in r["states"]] == list(range(120, 193))
        error = abs(np.array([s["value"] for s in r["states"]]) - peak * a)
        print(
            "H.264 common baseline",
            kind,
            model["unit"],
            "MAE max",
            np.round([np.mean(error), max(error)], 5),
        )
        assert max(error) < 0.4

    frames, _ = synthetic("slide", n=61, metric=False)
    for row in frames:
        row.pop("H")
    for args in (
        {"missing": 30},
        {"blocked": "hand_near"},
        {"blocked": "clipped"},
        {"options": {"motion": ANCHORS}},
    ):
        r = clip_motion(frames, **args)
        assert not r["projected_arcs"] and not r["superseded_windows"]
        assert all("baseline_frame" not in c for c in r["constraints"])
        if "missing" in args:
            assert all(s["frame"] != 150 for s in r["states"])
            assert all(not w["first"] < 150 < w["last"] for w in r["windows"])
        if "options" in args:
            assert [w["anchors"] for w in r["windows"]] == ["manual", "automatic"]


def suite():
    check_continuous()
    check_projected()
    check_motion_export()
    check_continuous_export()
    for seed in (1, 19, 51):
        check(f"automatic slide {seed}", "slide", "slide", seed=seed)
        check(f"automatic hinge {seed}", "rotation", "rotation", seed=seed)
    check("anchored slide", "slide", "slide", ANCHORS)
    check("anchored rotation", "rotation", "rotation", ANCHORS)
    check("global motion only", "fixed", "fixed")
    check("anchored possible shape change", "flex", "possible_flex", ANCHORS)
    check("projection only", "slide", "slide", metric=False)
    check("image hinge", "rotation", "rotation", metric=False, seed=2)
    check("frontal slide", "approach", "slide", metric=False)
    check("inconsistent return", "bad_return", None)
    gap = check("occlusion", "slide", None, occlude=True)
    assert not gap["states"][12]["observed"]
    # Valid calibration is local. A single unsupported frame invalidates the
    # metric interpretation of the entire motion window, including its pivot.
    for kind, reason in (
        ("slide", "reference hull"),
        ("rotation", "reference hull"),
        ("remote_hinge", "pivot"),
        ("drift", "residual"),
    ):
        rows, _ = synthetic(kind)
        if kind == "slide":
            rows[14]["hull_px"] = [[25, 2], [277, 2], [277, 297], [25, 297]]
        if kind == "rotation":
            rows[-1].pop("hull_px")
        if kind == "remote_hinge":
            rows[0]["hull_px"] = [[25, 2], [477, 2], [477, 297], [25, 297]]
        result = analyze_motion(rows, ANCHORS)
        assert result["scope"] == "image_2d" and reason in result["warnings"][0]
        assert '"mm"' not in json.dumps(result, allow_nan=False)
        if kind == "drift":
            refit = analyze_motion([dict(row, H=None) for row in rows], ANCHORS)
            assert (
                result["constraints"] == refit["constraints"]
                and result["states"] == refit["states"]
            )
            assert result["constraints"][0]["unit"] == "px"
            # The configured limit can tighten but cannot relax the 0.2 mm screen.
            assert (
                analyze_motion(rows, dict(ANCHORS, limit_mm=1))["scope"] == "image_2d"
            )
    rows, _ = synthetic("slide")
    assert analyze_motion(rows, dict(ANCHORS, limit_mm=0.001))["scope"] == "image_2d"
    rows, _ = synthetic("slide", metric=False)
    assert not analyze_motion(rows[:5])["constraints"]
    rows[3]["H"] = np.eye(3).tolist()
    assert analyze_motion(rows)["scope"] == "image_2d"
    for row in rows:
        row["H"] = np.zeros((3, 3)).tolist()
    assert analyze_motion(rows)["scope"] == "image_2d"
    for row in rows:
        row["image"][:] = 0
    assert analyze_motion(rows)["status"] == "insufficient"
    try:
        analyze_motion(rows, {"moving_roi": [0, 0, 1, 1], "base_roi": [0, 0, 1, 1]})
    except ValueError:
        pass
    else:
        raise AssertionError("overlapping anchor regions accepted")


RBO = {
    "ikea08_o": ("ed550037639b08ca30c45cad48a1d06b", [110, 30, 507, 420]),
    "ikea09_o": ("c314b9eefa2cb27c84306bd019a27b6b", [110, 30, 507, 420]),
    "pliers13_o": ("b33617f05957ec0239cfe47a673e57a7", [190, 110, 328, 198]),
    "foldingrule09_o": ("9e0b760107a74ecbbab479fb0c034463", [132, 195, 370, 280]),
}


def rbo(folder):
    """Compute on raw RBO RGB. Only then align the separate motion-capture track."""
    for name, (checksum, box) in RBO.items():
        path = folder / f"{name}.tar.gz"
        with path.open("rb") as stream:
            assert hashlib.file_digest(stream, "md5").hexdigest() == checksum, path
        images = {}
        with tarfile.open(path, mode="r|gz") as archive:
            for member in archive:
                if (
                    member.isfile()
                    and "/camera_rgb/" in member.name
                    and member.name.endswith(".png")
                ):
                    data = archive.extractfile(member).read()
                    images[Path(member.name).stem] = cv.imdecode(
                        np.frombuffer(data, np.uint8), cv.IMREAD_COLOR
                    )
                if member.isfile() and member.name.endswith("_joint_states.csv"):
                    raw = archive.extractfile(member).read()
        samples = [
            {
                "image": image,
                "bbox": box,
                "polygon": None,
                "frame": int(key[:6]),
                "time_s": float(key[7:]),
            }
            for key, image in sorted(images.items())
        ]
        result = analyze_motion(samples)
        json.dumps(result, allow_nan=False)
        print(
            name,
            result["status"],
            result["observed_frames"],
            "/",
            len(samples),
            result["constraints"],
        )
        assert result["scope"] == "image_2d"
        if name not in ("ikea08_o", "ikea09_o"):
            assert result["status"] == "insufficient"
            continue
        truth = list(csv.DictReader(io.StringIO(raw.decode())))
        times = np.array([int(r["field.header.stamp"]) * 1e-9 for r in truth])
        states = [
            s
            for s in result["states"]
            if s["observed"] and times[0] <= s["time_s"] <= times[-1]
        ]
        if name == "ikea09_o":
            # The RBO cabinet has a separate tracked door joint, in radians.
            # No amplitude fit or endpoint rescaling for the angular result.
            values = np.rad2deg([float(r["field.position1"]) for r in truth])
            c = result["constraints"][0]
            assert c["type"] == "rotation" and c["model"] == "projected_ellipse_phase"
            observed = np.array([s["value"] for s in states])
            target = np.interp([s["time_s"] for s in states], times, values)
            target -= target[0]
            observed -= observed[0]
            error = abs(observed - target)
            active = (target > 0.05 * max(target)) & (target < 0.95 * max(target))
            print("Door", len(states), "matched", active.sum(), "active")
            print(
                "Angle MAE P95 max active_MAE (degrees)",
                np.round(
                    [
                        np.mean(error),
                        np.percentile(error, 95),
                        max(error),
                        np.mean(error[active]),
                    ],
                    4,
                ),
            )
            print(
                "Target and estimated excursion (degrees)",
                np.round([np.ptp(target), np.ptp(observed)], 4),
            )
            assert len(states) >= 0.8 * len(samples) and np.mean(error) < 5
            assert np.mean(error[active]) < 5 and max(error) < 10
            # Isolate codec and windowing with the supplied product rectangle.
            # No automatic segmentation or hand detection runs in this check.
            arc = clip_motion(samples)["projected_arcs"][0]
            assert arc["image_size"] == [640, 480]
            codec_angles = np.array(
                [
                    s["value"]
                    for s in arc["states"]
                    if s["observed"] and times[0] <= s["time_s"] <= times[-1]
                ]
            )
            assert len(codec_angles) == len(target)
            codec_error = abs((codec_angles - codec_angles[0]) - target)
            print(
                "Door re-encoded MAE P95 max (degrees)",
                np.round(
                    [
                        np.mean(codec_error),
                        np.percentile(codec_error, 95),
                        max(codec_error),
                    ],
                    4,
                ),
            )
            assert np.mean(codec_error) < 5 and max(codec_error) < 10
            continue
        values = np.array([float(r["field.position0"]) for r in truth])
        assert result["constraints"][0]["type"] == "slide"

        def normalize(x):
            start, end = np.median(x[:8]), np.median(x[-8:])
            return (x - start) / (end - start)

        target = normalize(np.interp([s["time_s"] for s in states], times, values))
        moving = (target > 0.05) & (target < 0.95)
        maes = []
        print("Matched", len(states), "moving", moving.sum())
        for key in ("value", "adjusted_px_if_frontal", "depth_ratio_if_frontal"):
            error = abs(normalize(np.array([s[key] for s in states])) - target) * 100
            maes.append(np.mean(error[moving]))
            print(
                key,
                "MAE, P95, moving MAE in % of stroke",
                np.round([error.mean(), np.percentile(error, 95), maes[-1]], 3),
            )
        assert maes[1] < maes[0] and maes[2] < maes[0]


if __name__ == "__main__":
    cv.setNumThreads(1)
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--rbo", type=Path, help="Folder with the four original RBO .tar.gz archives"
    )
    parser.add_argument(
        "--motion-sweep",
        action="store_true",
        help="Check 14 additional synthetic planar sequences",
    )
    args = parser.parse_args()
    suite()
    if args.motion_sweep:
        check_motion_sweep()
    if args.rbo:
        rbo(args.rbo)
    print("PASS")
