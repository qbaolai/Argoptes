"""Offline end-to-end video trials with known appearance intervals and dimensions."""

import json
import sys
import tempfile
from pathlib import Path

import av
import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


def product(image, index, x, y):
    # Same table and camera throughout. Vary silhouette, aspect ratio and paint.
    hue = (index * 84 + 105) % 180
    paint = cv.cvtColor(np.uint8([[[hue, 218, 175]]]), cv.COLOR_HSV2BGR)
    color = paint[0, 0].tolist()
    d = 76 + (13 * index) % 35
    h = 22 + (7 * index) % 17
    poly = np.int32(
        [
            [-d, -h],
            [d - 16, -h],
            [d, 0],
            [d - 16, h],
            [-d, h],
            [-d, 11],
            [-d + 14 + index, 11],
            [-d + 14 + index, -11],
            [-d, -11],
        ]
    )
    cv.fillPoly(image, [poly + (x, y)], color)
    cv.circle(image, (x + 36, y), 9, (246, 246, 246), -1)


def fixture(path, schedule, gap_frame=None):
    writer = cv.VideoWriter(str(path), cv.VideoWriter_fourcc(*"MJPG"), 10, (640, 360))
    assert writer.isOpened()
    ns = 0
    times = []
    truth = []
    try:
        for count, ids in schedule:
            start = len(times)
            truth.extend((k, start, start + count - 1) for k in ids)
            for i in range(count):
                if len(times) == gap_frame:
                    ns += 1_500_000_000
                image = np.full((360, 640, 3), 246, np.uint8)
                for j, k in enumerate(ids):
                    x = 320 if len(ids) == 1 else 158 + 322 * j
                    product(image, k, x + 2 * (i % 5), 180)
                writer.write(image)
                times.append(ns)
                ns += (65, 110, 90, 121)[i % 4] * 1_000_000
    finally:
        writer.release()
    stamp = Path(str(path) + ".timestamps.csv")
    stamp.write_text(
        "frame,elapsed_ns\n" + "".join(f"{i},{t}\n" for i, t in enumerate(times)),
        encoding="ascii",
    )
    return truth, times


def scale_fixture(path):
    # Ideal flat C01, 4 pixels per mm. Object corners lie on the same plane.
    board = cv.aruco.CharucoBoard(
        (7, 10), 24.0, 16.0, cv.aruco.getPredefinedDictionary(cv.aruco.DICT_4X4_50)
    )
    base = cv.cvtColor(board.generateImage((672, 960)), cv.COLOR_GRAY2BGR)
    writer = cv.VideoWriter(str(path), cv.VideoWriter_fourcc(*"MJPG"), 10, (672, 960))
    assert writer.isOpened()
    try:
        for j in range(10):
            image = base.copy()
            cv.rectangle(image, (176 + j, 420), (496 + j, 540), (175, 104, 40), -1)
            writer.write(image)
    finally:
        writer.release()


def _tagged_cases(tmp):
    import video_twin

    dictionary = cv.aruco.getPredefinedDictionary(cv.aruco.DICT_4X4_50)
    for name, schedule in {
        "same_shape_aba": [[42], [43], [42]],
        "concurrent_tags": [[42, 43]],
        "collision": [[42, 42]],
    }.items():
        path = tmp / (name + ".avi")
        writer = cv.VideoWriter(
            str(path), cv.VideoWriter_fourcc(*"MJPG"), 10, (640, 360)
        )
        assert writer.isOpened()
        try:
            for pair in schedule:
                image = np.full((360, 640, 3), 246, np.uint8)
                for j, tag in enumerate(pair):
                    x = 320 if len(pair) == 1 else 162 + j * 318
                    cv.rectangle(
                        image, (x - 102, 115), (x + 102, 245), (190, 60, 115), -1
                    )
                    cv.rectangle(
                        image, (x - 43, 137), (x + 43, 223), (255, 255, 255), -1
                    )
                    image[150:210, x - 30 : x + 30] = cv.aruco.generateImageMarker(
                        dictionary, tag, 60
                    )[:, :, None]
                for _ in range(6):
                    writer.write(image)
        finally:
            writer.release()
        if name == "same_shape_aba":
            untold = video_twin.analyze({"path": str(path)})
            # Same silhouette and no declared physical identifier.
            assert all(
                a["identity"] != "physical_tag"
                for p in untold["products"]
                for a in p["appearances"]
            )
        result = video_twin.analyze({"path": str(path), "identity_tags": [42, 43]})
        groups = [p["appearances"] for p in result["products"]]
        assert len(groups) == 2
        appearances = [a for group in groups for a in group]
        assert all(not a["conditional_observations"] for a in appearances)
        state = "tag_collision" if name == "collision" else "physical_tag"
        assert all(a["identity"] == state for a in appearances)
        if name == "same_shape_aba":
            assert [[(a["first"], a["last"]) for a in group] for group in groups] == [
                [(0, 5), (12, 17)],
                [(6, 11)],
            ]
        else:
            assert [(a["first"], a["last"]) for a in appearances] == [(0, 5), (0, 5)]
        print(name, len(groups), "groups", len(appearances), state)


def _cases(tmp):
    import video_twin

    tests = {
        "abrupt": [(7 + (j % 3), [j]) for j in range(15)],
        "returns": [(10, [0]), (6, []), (7, [1]), (5, []), (11, [0])],
        "together": [(15, [0, 1])],
        "delay": [(8, [2]), (9, [2])],
    }
    input_count = output_count = 0
    peak_ms = 0
    for name, sequence in tests.items():
        path = tmp / (name + ".avi")
        truth, times = fixture(path, sequence, 8 if name == "delay" else None)
        input_count += len(times)
        result = video_twin.analyze({"path": str(path)})
        root = Path(result["report"]).parent
        report = json.loads((Path(result["report"])).read_text(encoding="utf8"))
        products = report["products"]
        appearances = sorted(
            [a for p in products for a in p["appearances"]], key=lambda a: a["first"]
        )
        actual = [(a["first"], a["last"]) for a in appearances]
        expected = [(first, last) for _, first, last in truth]
        print(name, len(products), "groups", len(appearances), "appearances")
        assert actual == expected, (name, actual, expected)
        assert len({p["id"] for p in products}) == len(products)
        assert len({a["id"] for a in appearances}) == len(appearances)
        assert len(products) == len(truth)
        if name in ("returns", "delay"):
            # An appearance is a candidate for review, not proof of shared identity.
            assert appearances[0]["id"] in appearances[-1]["possible_same"]
        sides = set()
        for a in appearances:
            first, last = a["first"], a["last"]
            assert abs(a["start_s"] - times[first] / 1e9) < 0.001
            if last + 1 < len(times):
                assert abs(a["end_s"] - times[last + 1] / 1e9) < 0.001
            # Do not merely trust metadata. Decode the actual cut and compare to
            # the independently generated capture times, not nominal AVI FPS.
            with av.open(str(root / a["clip"])) as cut:
                got = [float(f.pts * f.time_base) for f in cut.decode(video=0)]
            want = [(t - times[first]) / 1e9 for t in times[first : last + 1]]
            np.testing.assert_allclose(got, want, atol=0.001)
            output_count += len(got)
            peak_ms = max(
                peak_ms, max(abs(u - v) for u, v in zip(got, want, strict=True)) * 1000
            )
            geometry = json.loads((root / a["geometry"]).read_text(encoding="utf8"))
            assert not geometry["conditional_observations"]
            assert geometry["measurements"]
            for row in geometry["measurements"]:
                assert row["unit"] != "mm"
                assert row["appearance"] == a["id"]
                assert first <= row["frame"] <= last
                assert (root / row["overlay"]).is_file()
            if name == "together":
                centers = [
                    np.mean(row["endpoints"], axis=0)[0]
                    for row in geometry["measurements"]
                ]
                assert max(centers) < 260 or min(centers) > 380
                sides.add(max(centers) < 260)
            assert (root / a["motion"]).is_file()
        if name == "together":
            assert len(sides) == 2
        assert Path(result["report"]).is_file() and Path(result["review"]).is_file()
    print(
        f"Timebase: {input_count} source frames, {output_count} cut frames, max {peak_ms:.4f} ms"
    )
    path = tmp / "plane.avi"
    scale_fixture(path)
    expected = {"length": 80, "width": 30}
    for printed, plane in ((False, False), (False, True), (True, False), (True, True)):
        result = video_twin.analyze(
            {
                "path": str(path),
                "verified_plane": plane,
                "print_verified": printed,
                "views_per_appearance": 10,
            }
        )
        report = Path(result["report"])
        products = json.loads(report.read_text(encoding="utf8"))["products"]
        assert len(products) == 1
        appearance = products[0]["appearances"][0]
        geometry = json.loads(
            (report.parent / appearance["geometry"]).read_text(encoding="utf8")
        )
        metric = [r for r in geometry["measurements"] if r["unit"] == "mm"]
        assert {r["feature"] for r in metric} == set(expected)
        if not (printed and plane):
            assert not geometry["conditional_observations"]
            assert all(r["scope"] == "board_projection" for r in metric)
            continue
        released = geometry["conditional_observations"]
        assert {r["feature"] for r in released} == set(expected)
        assert {r["frame"] for r in released} == set(range(10))
        errors = [abs(r["value"] - expected[r["feature"]]) for r in released]
        assert max(errors) <= 0.5, errors
        print(
            f"ideal C01: {len(errors)} values, MAE {np.mean(errors):.3f} mm, max {max(errors):.3f} mm"
        )


def test_twin_scenes():
    import video_frames

    base = video_frames.ROOT / "Studio"
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=base) as d:
        tmp = Path(d)
        previous = video_frames.ROOT
        try:
            video_frames.ROOT = tmp / "Argoptes"
            _cases(tmp)
            _tagged_cases(tmp)
        finally:
            video_frames.ROOT = previous


if __name__ == "__main__":
    test_twin_scenes()
