"""Reproduce three 72-clip C01 trials on simulated rectangular plates.

Run with --suite both --keep to retain inputs, truth, signed errors and summaries.
The reserve cameras were held out for the first estimator. The blind set was
generated before testing the new neutral-edge estimator. All are now public. Scores concern synthetic coplanar parts only.
"""

import argparse
import csv
import hashlib
import itertools
import json
import sys
import tempfile
from contextlib import nullcontext
from pathlib import Path

import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import video_frames
import video_metric as vm
import video_scene as vs


def generate(root, reserve, blind=False):
    """Render six frames per clip. Keep truth out of the estimators."""
    if blind:
        seed = 29581163
        W, H = 688, 880
        colors = [
            (82, 157, 64),
            (161, 92, 43),
            (192, 124, 89),
            (148, 55, 119),
            (106, 106, 106),
            (183, 186, 182),
        ]
        sizes = [(73, 25), (90, 42), (65, 19), (63, 41), (79, 35), (93, 31)]
        depths = (342, 393)
        focals = (776, 883, 1008)
        angles = np.array([0.17, 0.155, 0.297])
    elif reserve:
        seed = 6178237
        W, H = 704, 896
        colors = [
            (36, 135, 98),
            (157, 81, 38),
            (197, 110, 53),
            (146, 61, 144),
            (87, 125, 73),
            (177, 180, 181),
        ]
        sizes = [(83, 23), (88, 43), (68, 18), (61, 46), (72, 36), (92, 32)]
        depths = (351, 401)
        focals = (798, 904, 1032)
        angles = np.array([0.18, 0.14, 0.34])
    else:
        seed = 830021
        W, H = 656, 864
        colors = [
            (65, 144, 89),
            (136, 81, 39),
            (179, 84, 35),
            (153, 70, 132),
            (105, 112, 124),
            (196, 202, 211),
        ]
        sizes = [(68, 26), (94, 40), (80, 20), (74, 44), (60, 38), (96, 30)]
        depths = (336, 382)
        focals = (748, 859, 979)
        angles = np.array([0.16, 0.18, 0.2])
    rng = np.random.default_rng(seed)
    dictionary = cv.aruco.getPredefinedDictionary(cv.aruco.DICT_4X4_50)
    board = cv.aruco.CharucoBoard((7, 10), 24.0, 16.0, dictionary)
    # Eight texels per mm. Half-open slices give the exact support width.
    base = cv.cvtColor(board.generateImage((1344, 1920)), cv.COLOR_GRAY2BGR)
    yy, xx = np.indices((H, W), dtype=np.float32)
    allcases = []
    presentations = itertools.product(colors, focals, depths, (0, 1))
    for i, (paint, focal, z, dim) in enumerate(presentations):
        length, width = sizes[(i // 12 + i // 2) % len(sizes)]
        angle = rng.uniform(-angles, angles)
        R = cv.Rodrigues(angle)[0]
        P = np.column_stack((R[:, :2], [0, 0, z]))
        K = np.array([[focal, 0, (W - 1) / 2], [0, focal, (H - 1) / 2], [0, 0, 1.0]])
        uv = np.array([[0.125, 0, -671.5 / 8], [0, 0.125, -959.5 / 8], [0, 0, 1.0]])
        # Average four rays per sensor pixel.
        supersample = np.array([[2, 0, 0.5], [0, 2, 0.5], [0, 0, 1.0]])
        M = K @ P @ uv
        noise_seed = int(rng.integers(0, 1000000000))
        noise = np.random.default_rng(noise_seed)
        phase = noise.uniform(0, 2 * np.pi)
        gradient = (xx / W - 0.5) * np.sin(phase) + (yy / H - 0.5) * np.cos(phase)
        if blind:
            gain = (0.695 if dim else 0.954) + (0.213 if dim else 0.067) * gradient
            gain -= 0.137 * ((xx / W - 0.48) ** 2 + (yy / H - 0.52) ** 2)
            sigma = 6.85 if dim else 1.73
        elif reserve:
            gain = (0.73 if dim else 0.971) + (0.225 if dim else 0.08) * gradient
            gain -= 0.18 * ((xx / W - 0.52) ** 2 + (yy / H - 0.47) ** 2)
            sigma = 7.0 if dim else 2.0
        else:
            gain = (0.72 if dim else 0.945) + (0.19 if dim else 0.045) * gradient
            sigma = 6.2 if dim else 1.5
        u, v = noise.integers([-42, -126], [42, 126]) + [672, 960]
        path = root / f"plate-{i:03d}.avi"
        writer = cv.VideoWriter(str(path), cv.VideoWriter_fourcc(*"MJPG"), 12, (W, H))
        assert writer.isOpened(), path
        try:
            for t in range(6):
                im = base.copy()
                im[
                    v - 4 * width : v + 4 * width,
                    u + t - 4 * length : u + t + 4 * length,
                ] = paint
                move = np.eye(3)
                move[:2, 2] = [2.4 * np.sin(t * 0.32 + phase), 1.6 * np.cos(t * 0.43)]
                view = cv.warpPerspective(
                    im,
                    supersample @ move @ M,
                    (W * 2, H * 2),
                    borderValue=(246, 246, 246),
                )
                view = cv.resize(view, (W, H), interpolation=cv.INTER_AREA)
                grain = noise.normal(0, sigma, (H, W, 1)).astype(np.float32)
                view = np.clip(view * gain[:, :, None] + grain, 0, 255).astype("uint8")
                writer.write(view)
        finally:
            writer.release()
        allcases.append(
            {
                "file": path.name,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "paint": paint,
                "dim": bool(dim),
                "z": z,
                "f": focal,
                "target": {"length": length, "width": width},
                "angles": angle.tolist(),
                "seed": noise_seed,
            }
        )
    (root / "truth.json").write_text(json.dumps(allcases, indent=2), encoding="utf8")
    return allcases


def sample_views(path, frames):
    samples = []
    cap = cv.VideoCapture(str(path))
    try:
        for t in range(6):
            ok, image = cap.read()
            assert ok, path
            if t not in frames:
                continue
            detected = vs.detect(image, {})[0]
            if detected:
                sample = vs.refine(image, detected[0], image.shape[1::-1])
                sample.update(frame=t, time_s=t / 12, calibration=vm.board(image, {}))
                samples.append(sample)
    finally:
        cap.release()
    return samples


def score(root, case, frames):
    """Compare conditional dimensions and raw extrema on identical released axes."""
    samples = sample_views(root / case["file"], frames)
    result = vm.measure(samples, {"verified_plane": True, "print_verified": True})
    assert not result["independent_physical_validation"]
    by_frame = {s["frame"]: s for s in samples}
    geometries = {g["frame"]: g for g in result["geometry"]}
    rows = []
    for t in frames:
        s = by_frame.get(t)
        for j, (feature, target) in enumerate(case["target"].items()):
            item = {
                "file": case["file"],
                "color": str(case["paint"]),
                "focal": case["f"],
                "depth": case["z"],
                "dim": case["dim"],
                "feature": feature,
                "frame": t,
                "target": target,
                "seen": s is not None,
                "accepted": False,
                "estimator": geometries.get(t, {}).get("estimator"),
                "warnings": "|".join(result["warnings"]),
                "err_mm": None,
                "raw_err_mm": None,
            }
            found = [
                r
                for r in result["measurements"]
                if r["frame"] == t and r["feature"] == feature and r["conditional"]
            ]
            if found:
                assert len(found) == 1 and found[0]["unit"] == "mm"
                assert s["calibration"] and geometries[t]["native_edges"]
                if not s["native_refined"]:
                    assert len(geometries[t]["edge_support"]) == 4
                    assert geometries[t]["estimator"] == "luma_midpoint"
                raw = s["polygon"] if s["native_refined"] else s["gray_candidate"]
                contour = vm.image_to_plane(s["calibration"], np.asarray(raw))
                rect = cv.minAreaRect(contour.astype(np.float32))[1]
                item.update(
                    accepted=True,
                    err_mm=float(found[0]["value"] - target),
                    raw_err_mm=sorted(rect, reverse=True)[j] - target,
                )
            rows.append(item)
    return rows


def summary(rows):
    observed = {(r["file"], r["frame"]) for r in rows if r["seen"]}
    actual = [r for r in rows if r["accepted"]]
    stats = {
        "clips": len({r["file"] for r in rows}),
        "released_clips": len({r["file"] for r in actual}),
        "views": len({(r["file"], r["frame"]) for r in rows}),
        "seen": len(observed),
        "potential": len(rows),
        "released": len(actual),
    }
    for key in ("err_mm", "raw_err_mm"):
        errors = np.array([r[key] for r in actual])
        if not len(errors):
            continue
        assert np.isfinite(errors).all()
        stats[key] = {
            "mae": round(float(np.mean(abs(errors))), 5),
            "p95": round(float(np.percentile(abs(errors), 95)), 5),
            "maximum": round(float(max(abs(errors))), 5),
            "over_limit": int(np.count_nonzero(abs(errors) > 0.5)),
        }
    return stats


def run(suite, keep=False):
    reserve = suite != "development"
    base = video_frames.ROOT / "Motion"
    base.mkdir(parents=True, exist_ok=True)
    with (
        nullcontext(tempfile.mkdtemp(dir=base, prefix="Plate-"))
        if keep
        else tempfile.TemporaryDirectory(dir=base)
    ) as directory:
        root = Path(directory)
        if keep:
            print("Evidence", root, flush=True)
        cases = generate(root, reserve, suite == "blind")
        frames = (0, 2, 4) if reserve else (1, 3, 5)
        rows = [row for case in cases for row in score(root, case, frames)]
        with (root / "scores.csv").open("w", encoding="utf8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        stats = summary(rows)
        report = {"suite": suite, "opencv": cv.__version__, "overall": stats}
        for key in ("color", "dim", "depth", "focal", "feature", "estimator"):
            for target in sorted({r[key] for r in rows}, key=str):
                report[f"{key}-{target}"] = summary(
                    [r for r in rows if r[key] == target]
                )
        (root / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
        print(suite, json.dumps(stats), flush=True)
        print("Luminance midpoint", report.get("estimator-luma_midpoint"), flush=True)
        print("Chroma midpoint", report.get("estimator-chroma_midpoint"), flush=True)
        assert (
            stats["clips"] == 72 and stats["views"] == 216 and stats["potential"] == 432
        )
        # Exercise actual releases. A detector that abstains everywhere cannot pass.
        assert stats["released"] >= stats["potential"] * 0.6
        assert stats["err_mm"]["mae"] < stats["raw_err_mm"]["mae"]
        assert stats["err_mm"]["p95"] <= 0.5
        assert stats["err_mm"]["over_limit"] <= stats["raw_err_mm"]["over_limit"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--suite",
        choices=("development", "reserve", "both", "blind"),
        default="reserve",
    )
    parser.add_argument(
        "--keep",
        action="store_true",
        help="Save generated clips and scores under the media root",
    )
    args = parser.parse_args()
    for name in ("development", "reserve") if args.suite == "both" else (args.suite,):
        run(name, args.keep)
