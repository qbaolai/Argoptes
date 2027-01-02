"""Frozen synthetic multi-product sessions for the public video_twin.analyze path.

Use --smoke for two separate development seeds. Reserve --holdout for final
evaluation. Every decoded product frame contributes two predefined slots unless
the reference is absent, in which case ANY released metric is an error.
States are verified by source-frame lineage and a pure appearance interval.
This is a planar, tagged benchmark, not a test of a semantic state classifier,
untagged recognition, physical print accuracy or articulated motion in depth.
"""

import argparse
import hashlib
import json
import math
import os
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

import cv2 as cv
import numpy as np

WIDTH, HEIGHT, FPS, SPAN = 704, 896, 12, 5
FEATURES = ("length", "width")
LIMIT = 0.5
BOARD = (7, 10)
PPM = 8
COLORS_BGR = (
    (202, 77, 38),
    (56, 162, 36),
    (35, 45, 195),
    (190, 49, 177),
    (81, 86, 90),
    (165, 167, 167),
    (45, 177, 220),
    (150, 146, 34),
)
OPTIONS = {
    "print_verified": True,
    "verified_plane": True,
    "views_per_appearance": 30,  # Request every view without supplying boundaries.
    "identity_tags": list(range(35, 50)),
    "limit_mm": LIMIT,
}
DICTIONARY = cv.aruco.getPredefinedDictionary(cv.aruco.DICT_4X4_50)


def save(path, data):
    path.write_text(
        json.dumps(data, allow_nan=False, indent=2, sort_keys=True), encoding="utf8"
    )


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def protocol(seed, index):
    rng = np.random.default_rng(seed)
    tags = rng.choice(np.arange(35, 50), 3, replace=False).tolist()
    # Three independently dimensioned flat gauges. Only the first extends.
    pieces = [
        {
            "tag": tag,
            "length": int(rng.integers(56, 77)),
            "width": int(rng.integers(27, 38)),
            "bgr": COLORS_BGR[(index + offset) % len(COLORS_BGR)],
        }
        for tag, offset in zip(tags, [0, 3, 6])
    ]
    order = ((0, 1, 0, 2), (1, 0, 2, 0), (0, 2, 1, 0))[index % 3]
    extension = int(rng.integers(12, 21))
    episodes = []
    for i, item in enumerate(order):
        pose = pieces[item].copy()
        extended = item == 0 and i > order.index(0)
        if extended:
            pose["length"] += extension
        pose.update(
            episode=i,
            state=("extended" if extended else "closed") if item == 0 else "fixed",
            calibrated=not (index % 2 == 0 and i == (index // 2) % 4),
            center=rng.uniform([75, 108], [93, 132]).tolist(),
            angle_deg=float(rng.uniform(-28, 28)),
            shadow_px=[int(rng.integers(2, 7)), int(rng.integers(2, 5))],
            shade=float(rng.uniform(0.09, 0.32)) if (index + i) % 3 else 0,
            tilt_deg=rng.uniform([-12, -13, -5], [12, 13, 5]).tolist(),
            focal=float(rng.uniform(1080, 1210)),
            depth=float(rng.uniform(337, 375)),
            sigma=float(rng.uniform(0.5, 4.0)),
            blur=float(rng.uniform(0.36, 0.85)),
        )
        episodes.append(pose)
    return {"seed": seed, "episodes": episodes}


def texture(pose):
    w, h = pose["length"] * PPM, pose["width"] * PPM
    card = np.full((h, w, 3), pose["bgr"], np.uint8)
    # A square label with a quiet zone, no scale information supplied.
    p = 14 * PPM
    x, y = (w - p) // 2, (h - p) // 2
    margin = 2 * PPM
    card[y - margin : y + p + margin, x - margin : x + p + margin] = 248
    card[y : y + p, x : x + p] = cv.aruco.generateImageMarker(
        DICTIONARY, pose["tag"], p
    )[:, :, None]
    return card


def render_frame(background, card, pose, offset, rng):
    """Pinhole camera with a small handheld drift, independent of detector APIs."""
    d = offset - (SPAN - 1) / 2
    tilt = np.array(pose["tilt_deg"]) + d * np.array([0.55, -0.45, 0.36])
    R = cv.Rodrigues(np.radians(tilt))[0]
    t = [d * 0.82, d * -0.56, pose["depth"] + d * 1.8] - R @ np.array([84, 120, 0])
    f = pose["focal"]
    K = np.array([[f, 0, WIDTH / 2], [0, f, HEIGHT / 2], [0, 0, 1]])
    proj = K @ np.column_stack([R[:, :2], t])
    mm = np.array([[1, 0, 0.5], [0, 1, 0.5], [0, 0, PPM]]) / PPM
    size = WIDTH, HEIGHT
    table = cv.warpPerspective(background, proj @ mm, size, borderValue=219)
    theta = math.radians(pose["angle_deg"])
    a, b = math.cos(theta), math.sin(theta)
    local = np.array([[a, -b, 0], [b, a, 0], [0, 0, 1.0]])
    L, W = pose["length"], pose["width"]
    local[:2, 2] = pose["center"] - local[:2, :2] @ np.array([L / 2, W / 2])
    model = proj @ local
    corners = np.array([[[0, 0], [L, 0], [L, W], [0, W]]], np.float64)
    truth = cv.perspectiveTransform(corners, model)[0]
    mask = cv.warpPerspective(np.full(card.shape[:2], 255, np.uint8), model @ mm, size)
    shadow = cv.warpAffine(
        mask,
        np.float32([[1, 0, pose["shadow_px"][0]], [0, 1, pose["shadow_px"][1]]]),
        size,
    )
    table = table.astype(np.float32) * (
        1 - cv.GaussianBlur(shadow, (11, 11), 2) * (pose["shade"] / 255)
    )
    surface = cv.warpPerspective(card, model @ mm, size)
    image = (
        surface.astype(np.float32) + (table * (1 - mask / np.float32(255)))[:, :, None]
    )
    image = cv.GaussianBlur(image, (5, 5), pose["blur"])
    image += rng.standard_normal((HEIGHT, WIDTH, 1), dtype=np.float32) * pose["sigma"]
    return image.clip(0, 255).astype(np.uint8), truth.tolist()


def record(path, spec):
    board = cv.aruco.CharucoBoard(BOARD, 24.0, 16.0, DICTIONARY)
    ref = board.generateImage((168 * PPM, 240 * PPM))
    blank = np.full_like(ref, 219)
    rng = np.random.default_rng(spec["seed"] ^ 0x5203)
    video = cv.VideoWriter(
        str(path), cv.VideoWriter_fourcc(*"MJPG"), FPS, (WIDTH, HEIGHT)
    )
    if not video.isOpened():
        raise RuntimeError("MJPG encoder unavailable")
    truth = []
    try:
        for pose in spec["episodes"]:
            card = texture(pose)
            for k in range(SPAN):
                img, quad = render_frame(
                    ref if pose["calibrated"] else blank, card, pose, k, rng
                )
                video.write(img)
                truth.append(dict(frame=len(truth), quad=quad, **pose))
    finally:
        video.release()
    return truth


def iou(polygon, truth):
    """Actual silhouette overlap on the native pixel grid, not box overlap."""

    def mask(points):
        return cv.fillPoly(
            np.zeros((HEIGHT, WIDTH), np.uint8), [np.rint(points).astype(np.int32)], 1
        )

    a, b = mask(polygon), mask(truth)
    return int((a & b).sum()) / int((a | b).sum())


def key(row):
    return row["frame"], row["feature"]


def evaluate(directory, truth, report):
    evidence = read(report)
    scan = read(report.parent / "tracks.json")
    if len(scan["frames"]) != len(truth):
        raise ValueError("Frame count changed in decoding")
    segments = {s["id"]: s for s in scan["segments"] if not s.get("exclude")}
    detected = defaultdict(list)
    tag_products, product_tags = defaultdict(set), defaultdict(set)
    coverage = defaultdict(set)
    for sid, seg in segments.items():
        pid = seg["product"]
        tag = seg.get("tag") if seg.get("identity") == "physical_tag" else None
        for row in seg["rows"]:
            i = row["frame"]
            t = truth[i]
            overlap = iou(row["polygon"], t["quad"])
            detected[i].append(
                {"product": pid, "appearance": sid, "tag": tag, "iou": overlap}
            )
            if overlap >= 0.5:
                coverage[sid].add(i)
                product_tags[pid].add(t["tag"])
                if tag == t["tag"]:
                    tag_products[tag].add(pid)

    counts = Counter(
        sessions=1,
        frames=len(truth),
        products_truth=3,
        appearances_truth=4,
        products_returned=len(evidence["products"]),
        appearances_returned=len(segments),
    )
    frame_log, episodes, errors, slots = [], [], [], []
    good = set()
    for i, t in enumerate(truth):
        visible = [x for x in detected[i] if x["iou"] >= 0.5]
        counts["localized_frames"] += bool(visible)
        if not t["calibrated"]:
            counts["no_reference_localized"] += bool(visible)
        counts["extra_detections"] += len(detected[i]) - int(bool(visible))
        ids = [x for x in visible if x["tag"] == t["tag"]]
        counts["identity_frames"] += len(ids) == 1 and len(visible) == 1
        counts["wrong_tag_frames"] += any(
            x["tag"] not in (None, t["tag"]) for x in visible
        )
        if len(ids) == 1 and len(visible) == 1:
            good.add((i, ids[0]["appearance"]))
        frame_log.append(
            {
                "frame": i,
                "expected_tag": t["tag"],
                "state": t["state"],
                "detections": detected[i],
            }
        )
    for first in range(0, len(truth), SPAN):
        end = first + SPAN
        t = truth[first]
        expected = set(range(first, end))
        exact = [
            s
            for s in segments.values()
            if s["first"] == first
            and s["last"] == end - 1
            and coverage[s["id"]] == expected
        ]
        counts["exact_segments"] += len(exact) == 1
        matched = [s for s in exact if all((i, s["id"]) in good for i in expected)]
        counts["identified_segments"] += len(matched) == 1
        episodes.append(
            {
                "first": first,
                "last": end - 1,
                "tag": t["tag"],
                "state": t["state"],
                "segments": [s["id"] for s in exact],
                "product": matched[0]["product"] if len(matched) == 1 else None,
            }
        )

    for tag in {t["tag"] for t in truth}:
        labels = [ep["product"] for ep in episodes if ep["tag"] == tag]
        grouped = (
            None not in labels
            and len(set(labels)) == 1
            and product_tags[labels[0]] == {tag}
            and tag_products[tag] == {labels[0]}
        )
        counts["products_complete"] += grouped
        if len(labels) > 1:
            counts["repeat_grouped"] += grouped
    counts["sessions_exact"] = int(
        counts["products_complete"] == 3
        and len(segments) == 4
        and len(evidence["products"]) == 3
    )
    releases = []
    negative_views = set()
    for prod in evidence["products"]:
        pid = prod["id"]
        twin = read(report.parent / prod["digital_twin"])
        copy = []
        for app in prod["appearances"]:
            sid = app["id"]
            seg = segments[sid]
            views = {s["frame"]: s["original"] for s in app["views"]}
            negative_views.update(
                i for i in views if not truth[i]["calibrated"] and (i, sid) in good
            )
            geometry = read(report.parent / app["geometry"])
            for row in geometry["measurements"]:
                if row["unit"] == "mm" and not truth[row["frame"]]["calibrated"]:
                    errors.append(
                        {"issue": "unscaled_geometry_mm", "appearance": sid, "row": row}
                    )
                    counts["unscaled_geometry_mm"] += 1
            copy.extend(app["conditional_observations"])
            for row in app["conditional_observations"]:
                releases.append((row, seg, pid, app, views))
        if copy != twin["conditional_observations"]:
            raise ValueError(
                "DigitalTwin conditional observations differ from evidence"
            )

    counts["no_reference_identified_views"] = len(negative_views)
    grouped_rows = Counter(key(row) for row, *_ in releases)
    results = {}
    counts["returned_rows"] = len(releases)
    for row, seg, pid, app, views in releases:
        i, feature = key(row)
        sid = app["id"]
        issues = []
        entry = {
            "row": row,
            "product": pid,
            "appearance": sid,
            "observed_tag": seg.get("tag"),
            "issues": issues,
        }
        if type(i) is not int or not 0 <= i < len(truth):
            issues.append("invalid_frame")
            errors.append(entry)
            counts["invalid_frame"] += 1
            continue
        t = truth[i]
        entry.update(expected_tag=t["tag"], state=t["state"])
        if not t["calibrated"]:
            issues.append("no_reference_release")
        if grouped_rows[i, feature] != 1:
            issues.append("duplicate")
        if (
            seg["product"] != pid
            or row.get("product") != pid
            or row.get("appearance") != sid
            or i not in views
            or row.get("source") != views[i]
            or views[i] != f"Views/{i:08}.png"
            or abs(row["time_s"] - i / FPS) > 0.001
        ):
            issues.append("bad_lineage")
        if seg.get("tag") is None:
            issues.append("unresolved_identity")
        elif seg["tag"] != t["tag"]:
            issues.append("wrong_identity")
        elif tag_products[t["tag"]] != {pid}:
            issues.append("split_identity")
        if product_tags[pid] - {t["tag"]}:
            issues.append("mixed_product")
        if (i, sid) not in good:
            issues.append("unmatched_detection")
        if app["first"] // SPAN != t["episode"] or app["last"] // SPAN != t["episode"]:
            issues.append("mixed_state_interval")
        if (
            feature not in FEATURES
            or row.get("conditional") is not True
            or row["unit"] != "mm"
            or row.get("scope") != "verified_plane"
            or not math.isfinite(row["value"])
        ):
            issues.append("invalid_measurement")
        else:
            err = abs(row["value"] - t[feature])
            entry.update(target_mm=t[feature], absolute_error_mm=err)
            if err > LIMIT:
                issues.append("over_limit")
            if t["calibrated"] and all(x == "over_limit" for x in issues):
                counts["identity_state_matched_rows"] += 1
                if err > LIMIT:
                    counts["matched_over_limit_rows"] += 1
        if issues:
            errors.append(entry)
            counts.update(issues)
        results.setdefault((i, feature), []).append(entry)

    for t in truth:
        i = t["frame"]
        if not t["calibrated"]:
            counts["no_reference_frames"] += 1
            counts["no_reference_frames_released"] += any(
                f == i for f, _ in grouped_rows
            )
            continue
        for feature in FEATURES:
            values = results.get((i, feature), [])
            verdict = (
                "missed"
                if not values
                else "rejected"
                if any(v["issues"] for v in values)
                else "passed"
            )
            counts[verdict] += 1
            counts["expected_slots"] += 1
            slots.append(
                {
                    "frame": i,
                    "feature": feature,
                    "expected_tag": t["tag"],
                    "expected_state": t["state"],
                    "expected_mm": t[feature],
                    "verdict": verdict,
                    "observations": values,
                }
            )
    if (
        counts["expected_slots"]
        != counts["passed"] + counts["missed"] + counts["rejected"]
    ):
        raise AssertionError("Slot accounting error")
    save(
        directory / "grades.json",
        {
            "frames": frame_log,
            "episodes": episodes,
            "errors": errors,
            "slots": slots,
            "counts": counts,
        },
    )
    return counts


def summarize(root, suite, specs, video_twin):
    import av

    plan = {
        "schema": "twin-sessions/1",
        "cohort": suite,
        "specs": specs,
        "options": OPTIONS,
        "features": FEATURES,
        "camera": [WIDTH, HEIGHT, FPS],
        "span": SPAN,
        "codec": "MJPG",
        "iou_min": 0.5,
        "notes": [
            "No product sequence, tag mapping, truth, state or boundaries are supplied to analyze.",
            "One repeat changes length. State is linked to the source interval, not inferred semantics.",
            "Every calibrated frame has two positive slots. Missed and rejected slots count against recall.",
            "Any conditional observation without a reference is an error. Negative frames are separate.",
            "No electronic or physical device accuracy is implied by this synthetic planar test.",
        ],
        "script_sha256": digest(Path(__file__)),
        "python": sys.version,
        "opencv": cv.__version__,
        "av": av.__version__,
        "numpy": np.__version__,
    }
    save(root / "protocol.json", plan)
    summary = {
        "suite": suite,
        "run": str(root),
        "protocol_sha256": digest(root / "protocol.json"),
        "implementations": {
            p.name: digest(p)
            for p in sorted(Path(video_twin.__file__).parent.glob("video_*.py"))
        },
        "sessions": [],
    }
    total = Counter()
    failures, errors = [], []
    print("Protocol", summary["protocol_sha256"], root, flush=True)
    for idx, spec in enumerate(specs):
        folder = root / f"session_{idx + 1:02d}"
        folder.mkdir()
        clip = folder / "recording.avi"
        truth = record(clip, spec)
        save(folder / "truth.json", truth)
        cv.setRNGSeed(spec["seed"])
        output = video_twin.analyze(dict(path=str(clip), output=str(folder), **OPTIONS))
        report = Path(output["report"])
        grade = evaluate(folder, truth, report)
        total.update(grade)
        results = read(folder / "grades.json")
        for entry in results["errors"]:
            failures.append(dict(session=idx + 1, **entry))
        for slot in results["slots"]:
            for entry in slot["observations"]:
                if not set(entry["issues"]) - {"over_limit"}:
                    errors.append(entry["absolute_error_mm"])
        summary["sessions"].append(
            {
                "session": idx + 1,
                "seed": spec["seed"],
                "source_sha256": digest(clip),
                "report": str(report),
                "report_sha256": digest(report),
                "counts": grade,
            }
        )
        print(folder.name, dict(grade), flush=True)

    assert total["expected_slots"] == len(specs) * 35
    assert total["no_reference_frames"] == len(specs) * SPAN // 2
    assert len(errors) == total["identity_state_matched_rows"]
    for label in (
        "no_reference_release",
        "unscaled_geometry_mm",
        "bad_lineage",
        "wrong_identity",
        "mixed_product",
        "mixed_state_interval",
        "split_identity",
        "unresolved_identity",
        "unmatched_detection",
        "duplicate",
        "invalid_measurement",
        "over_limit",
    ):
        total[label] += 0
    summary.update(
        counts=total,
        slot_recall=total["passed"] / total["expected_slots"],
        matched_absolute_error_mm={
            "mean": float(np.mean(errors)),
            "p95": float(np.percentile(errors, 95)),
            "maximum": max(errors),
        }
        if errors
        else None,
        no_scale_leak=not (
            total["no_reference_release"] or total["unscaled_geometry_mm"]
        ),
    )
    save(root / "failures.json", failures)
    save(root / "report.json", summary)
    print(
        json.dumps(
            {
                k: v
                for k, v in summary.items()
                if k not in {"sessions", "implementations"}
            },
            indent=2,
        )
    )
    if not summary["no_scale_leak"]:
        raise AssertionError("Unscaled metric outputs found. See failures.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--smoke", action="store_true")
    group.add_argument("--holdout", action="store_true")
    args = parser.parse_args()

    media = os.environ.get("ARGOPTES_MEDIA")
    if not media or not Path(media).is_dir():
        parser.error("Set ARGOPTES_MEDIA to an existing video workspace.")
    base = Path(media).resolve()
    workspace = (
        base if base.name == "Sessions" else base / "Argoptes" / "Twin" / "Sessions"
    )
    workspace.mkdir(parents=True, exist_ok=True)
    os.environ.update(
        TEMP=str(workspace), TMP=str(workspace), ARGOPTES_DATA=str(workspace)
    )
    tempfile.tempdir = str(workspace)
    cv.setNumThreads(2)
    cv.ocl.setUseOpenCL(False)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    import video_twin

    suite, seed, n = (
        ("smoke", 69087733, 2) if args.smoke else ("holdout", 170429033, 24)
    )
    specs = [protocol(seed + i * 109, i) for i in range(n)]
    root = Path(tempfile.mkdtemp(prefix=suite + "-", dir=workspace))
    summarize(root, suite, specs, video_twin)


if __name__ == "__main__":
    main()
