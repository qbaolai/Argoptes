"""24 synthetic pinhole clips through the full decode, analysis and evidence pipeline."""

import json
import sys
import tempfile
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

DEPTH = 320.0  # mm. The renderer alone knows camera parameters and object lengths.
TAKES = {
    "pair": [(0, 6), (0, 6)],
    "return": [(0, 5), (9, 14), (18, 23)],
    "plate": [(0, 6)],
    "slide": [(0, 16)],
    "no_scale": [(0, 6)],
    "board_only": [],
}


def reference():
    board = cv.aruco.CharucoBoard(
        (7, 10), 24.0, 16.0, cv.aruco.getPredefinedDictionary(cv.aruco.DICT_4X4_50)
    )
    return cv.cvtColor(board.generateImage((672, 960)), cv.COLOR_GRAY2BGR)


def render(path, name, focal, dim):
    board = name in ("plate", "board_only")
    base = reference() if board else np.full((528, 960, 3), 244, np.uint8)
    size = (576, 768) if board else (640, 360)
    # The C01 plane is slightly oblique. Use 4 source pixels per mm and map
    # centers to centers. No pose, projection or ground truth is given to analyze.
    tilt = np.array([0.072, -0.096, 0.041]) if board else np.zeros(3)
    R = cv.Rodrigues(tilt)[0]
    P = np.column_stack((R[:, :2], [0, 0, DEPTH]))
    K = np.array([[focal, 0, size[0] / 2], [0, focal, size[1] / 2], [0, 0, 1.0]])
    h, w = base.shape[:2]
    H = (
        K
        @ P
        @ np.array([[0.25, 0, -(w - 1) / 8], [0, 0.25, -(h - 1) / 8], [0, 0, 1.0]])
    )
    rng = np.random.default_rng(173 + focal + int(dim))
    material = (174, 99, 45)
    if name == "slide":
        plate = np.full((112, 660, 3), material, np.uint8)
        shoe = np.full((130, 186, 3), (53, 136, 74), np.uint8)
        for texture in [plate, shoe]:
            for _ in range(texture.size // 420):
                p = rng.integers([6, 6], np.array(texture.shape[1::-1]) - 6)
                cv.circle(texture, tuple(p), 4, (216, 225, 223), -1)
    writer = cv.VideoWriter(str(path), cv.VideoWriter_fourcc(*"MJPG"), 12, size)
    assert writer.isOpened()
    count = max((t + 1 for _, t in TAKES[name]), default=7)
    try:
        for t in range(count):
            image = base.copy()
            if name in ("pair", "return"):
                for i, (a, b) in enumerate(TAKES[name]):
                    if a <= t <= b:
                        x = (250 if i == 0 else 710) if name == "pair" else 478
                        if i == 1:
                            cv.ellipse(
                                image,
                                (x, 255),
                                (119, 80),
                                20,
                                0,
                                360,
                                (44, 141, 65),
                                -1,
                            )
                            cv.rectangle(
                                image, (x + 60, 236), (x + 141, 274), (44, 141, 65), -1
                            )
                        else:
                            poly = np.int32(
                                [
                                    [-164, -58],
                                    [108, -58],
                                    [158, 0],
                                    [108, 58],
                                    [-164, 58],
                                ]
                            )
                            cv.fillPoly(image, [poly + [x, 260]], material)
                            cv.circle(image, (x - 100, 260), 20, (244, 244, 244), -1)
            elif name == "plate":
                cv.rectangle(
                    image, (168 + t * 2, 416), (504 + t * 2, 544), material, -1
                )
            elif name == "slide":
                # 0 -> 20 -> 0 mm relative travel while the entire base translates.
                x = 325 + 10 * min(t, 16 - t)
                image[270:382, 150:810] = plate
                image[141:271, x : x + 186] = shoe
            elif name == "no_scale":
                cv.circle(image, (480, 264), 112, material, -1)
                cv.circle(image, (480, 264), 84, (244, 244, 244), -1)
            shift = np.eye(3)
            shift[:2, 2] = [3 * np.sin(t * 0.46), 2 * np.cos(t * 0.34)]
            view = cv.warpPerspective(
                image, shift @ H, size, borderValue=(244, 244, 244)
            )
            if dim:
                gain = np.linspace(0.59, 0.88, size[0], dtype=np.float32)[None, :, None]
                noise = rng.normal(0, 5, (*view.shape[:2], 1)).astype(np.float32)
                view = np.clip(view * gain + noise, 0, 255).astype("uint8")
            writer.write(view)
    finally:
        writer.release()
    return count


def score(name, focal, result):
    root = Path(result["report"]).parent
    appearances = sorted(
        [a for p in result["products"] for a in p["appearances"]],
        key=lambda a: a["first"],
    )
    intervals = [(a["first"], a["last"]) for a in appearances]
    rows = []
    sides = set()
    for item in appearances:
        clip = cv.VideoCapture(str(root / item["clip"]))
        try:
            assert clip.isOpened()
            decoded = 0
            while clip.grab():
                decoded += 1
            assert decoded == item["last"] - item["first"] + 1
        finally:
            clip.release()
        geometry = json.loads((root / item["geometry"]).read_text(encoding="utf8"))
        for row in geometry["measurements"]:
            assert row["appearance"] == item["id"]
            assert item["first"] <= row["frame"] <= item["last"]
            assert (root / row["overlay"]).is_file()
            rows.append(row)
        if name == "pair":
            centers = [
                np.mean(r["endpoints"], axis=0)[0] for r in geometry["measurements"]
            ]
            if centers and max(centers) < 320:
                sides.add("left")
            if centers and min(centers) > 320:
                sides.add("right")
    metrics = {
        "intervals": intervals,
        "exact": intervals == TAKES[name],
        "products": len(result["products"]),
    }
    if name != "plate":
        assert not any(r["conditional"] or r["unit"] == "mm" for r in rows)
    if name == "pair":
        metrics["separate"] = len(sides) == 2
    elif name == "return":
        metrics["suggested"] = bool(
            len(appearances) == 3
            and appearances[0]["id"] in appearances[2]["possible_same"]
        )
    elif name == "plate":
        # cv.rectangle includes both endpoints. With 4 texels/mm the filled
        # support spans 337 x 129 texels. Report the old center span as well.
        target = {"length": (504 - 168 + 1) / 4, "width": (544 - 416 + 1) / 4}
        mm = [r for r in rows if r["unit"] == "mm" and r["feature"] in target]
        metrics["center_span_mm"] = [
            abs(r["value"] - (target[r["feature"]] - 0.25)) for r in mm
        ]
        metrics["projection_mm"] = [abs(r["value"] - target[r["feature"]]) for r in mm]
        metrics["released_mm"] = [
            abs(r["value"] - target[r["feature"]]) for r in mm if r["conditional"]
        ]
    elif name == "slide":
        metrics["motion_px"] = []
        for item in appearances:
            trace = json.loads((root / item["motion"]).read_text(encoding="utf8"))
            metrics["candidates"] = [c["type"] for c in trace["constraints"]]
            if metrics["candidates"] == ["slide"]:
                assert trace["constraints"][0]["unit"] == "px"
                for s in trace["states"]:
                    if s["value"] is not None:
                        truth = min(s["frame"], 16 - s["frame"]) * 2.5 * focal / DEPTH
                        metrics["motion_px"].append(abs(s["value"] - truth))
    elif name == "no_scale":
        metrics["rings_px"] = [
            abs(r["value"] - (56 if "outer" in r["feature"] else 42) * focal / DEPTH)
            for r in rows
            if r["feature"].startswith("ring_")
        ]
    return metrics


def run(keep=False):
    import video_frames
    import video_twin

    base = video_frames.ROOT / "Motion"
    base.mkdir(parents=True, exist_ok=True)
    results = []
    with (
        nullcontext(tempfile.mkdtemp(dir=base, prefix="Stress-"))
        if keep
        else tempfile.TemporaryDirectory(dir=base)
    ) as directory:
        if keep:
            print("Saved clips and evidence in", directory)
        for focal in (720, 900):
            for dim in (False, True):
                for name in TAKES:
                    path = Path(directory) / f"{name}-{focal}-{int(dim)}.avi"
                    count = render(path, name, focal, dim)
                    options = {
                        "path": str(path),
                        "output": directory,
                        "views_per_appearance": 3,
                    }
                    if name == "plate":
                        options.update(verified_plane=True, print_verified=True)
                    result = video_twin.analyze(options)
                    assert result["frames"] == count
                    metrics = score(name, focal, result)
                    if name == "plate" and not dim:
                        # Every keyframe must be paged from its lossless file.
                        # Assert that doing so changes neither measurements nor cuts.
                        with patch.object(video_twin, "_VIEW_BUDGET", 0):
                            paged = video_twin.analyze(options)
                        assert metrics == score(name, focal, paged)
                        for trial in (result, paged):
                            a = trial["products"][0]["appearances"][0]
                            root = Path(trial["report"]).parent
                            marks = [
                                (root / view["overlay"]).read_bytes()
                                for view in a["views"]
                            ]
                            if trial is result:
                                expected = marks
                            else:
                                assert marks == expected
                    results.append((name, metrics))
                    if keep:
                        print(result["report"])
                    summary = {
                        k: f"{len(v)} errors, max {max(v):.4f}"
                        if v and k.endswith(("_px", "_mm"))
                        else v
                        for k, v in metrics.items()
                    }
                    print(name, focal, "dim" if dim else "even", summary, flush=True)
    print("Exact cuts", sum(r["exact"] for n, r in results), "/", len(results))
    for key in (
        "projection_mm",
        "released_mm",
        "center_span_mm",
        "motion_px",
        "rings_px",
    ):
        err = [e for n, r in results for e in r.get(key, [])]
        print(
            key,
            len(err),
            "MAE P95 max",
            np.round([np.mean(err), np.percentile(err, 95), max(err)], 4)
            if err
            else None,
        )
    assert all(r["exact"] and r["products"] == len(TAKES[n]) for n, r in results)
    assert all(r.get("suggested", True) and r.get("separate", True) for n, r in results)
    for name, values in results:
        if name == "plate":
            assert (
                len(values["released_mm"]) == 6 and max(values["released_mm"]) <= 0.5
            ), values
            assert max(values["center_span_mm"]) <= 0.5
        elif name == "slide":
            assert len(values["motion_px"]) == 17 and max(values["motion_px"]) < 0.5, (
                values
            )
        elif name == "no_scale":
            assert len(values["rings_px"]) == 12 and max(values["rings_px"]) < 2, values


def test_twin_stress():
    run()


if __name__ == "__main__":
    run(keep="--keep" in sys.argv)
