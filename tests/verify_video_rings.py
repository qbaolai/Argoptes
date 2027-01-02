"""Synthetic contours and planar backprojection, including clutter-only cases."""

import json
import sys
from pathlib import Path

import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from video_metric import image_to_plane
from video_rings import rings


def scene(kind="ring", angle=26, seed=2):
    gray = np.full((440, 690), 226, np.uint8)
    c = (312, 215)
    if kind == "checker":
        y, x = np.indices(gray.shape)
        gray[(x // 50 + y // 50) % 2 == 0] = 30
    elif kind == "square":
        cv.rectangle(gray, (220, 135), (404, 295), 35, 15)
    elif kind != "blank":
        cv.ellipse(gray, c, (108, 80), angle, 0, 360, 43, -1, cv.LINE_AA)
        if kind != "disk":
            cv.ellipse(gray, c, (85, 63), angle, 0, 360, 226, -1, cv.LINE_AA)
        if kind == "partial":
            gray[:, :315] = 226
        if kind == "attachment":
            cv.rectangle(gray, (393, 193), (625, 248), 43, -1)
        if kind == "clip":
            gray = gray[:, 263:]
    gray = np.clip(
        gray.astype(float) + np.random.default_rng(seed).normal(0, 3, gray.shape),
        0,
        255,
    ).astype("uint8")
    return {
        "frame": 9,
        "time_s": 0.3,
        "image": cv.cvtColor(gray, cv.COLOR_GRAY2BGR),
        "bbox": [0, 0, gray.shape[1], gray.shape[0]],
    }


def varied_scenes():
    """Seven groups of twenty unseen textures, poses and sizes."""
    rng = np.random.default_rng(471)
    for kind in [
        "ring",
        "contrast",
        "clutter",
        "square",
        "disk",
        "negative",
        "chequer",
    ]:
        allerrs = []
        for i in range(20):
            d = rng.integers(55, 110)
            minor = round(rng.uniform(0.72, 0.98) * d)
            angle = rng.uniform(-90, 90)
            width = rng.uniform(0.7, 0.88)
            c = tuple(np.array([220, 167]) + rng.integers(-40, 40, 2))
            im = np.zeros((340, 480), np.uint8) + rng.integers(90, 190, dtype=np.uint8)
            if kind == "chequer":
                s = int(rng.integers(30, 65))
                yy, xx = np.indices(im.shape)
                im[(yy // s + xx // s) % 2 == 0] = 20
            if kind in ("negative", "clutter"):
                for _ in range(75):
                    x, y = rng.integers([0, 0], [480, 340])
                    cv.line(
                        im,
                        (x, y),
                        (
                            x + int(rng.integers(-80, 80)),
                            y + int(rng.integers(-100, 100)),
                        ),
                        int(rng.integers(0, 255)),
                        2,
                    )
            if kind in ("ring", "contrast", "clutter", "disk"):
                outer = im.copy()
                cv.ellipse(
                    im,
                    c,
                    (int(d), minor),
                    angle,
                    0,
                    360,
                    int(im[0, 0] - 30) if kind == "contrast" else 24,
                    -1,
                    cv.LINE_AA,
                )
                if kind != "disk":
                    hole = np.zeros_like(im)
                    cv.ellipse(
                        hole,
                        c,
                        (round(d * width), round(minor * width)),
                        angle,
                        0,
                        360,
                        1,
                        -1,
                    )
                    im[hole > 0] = outer[hole > 0]
            if kind == "square":
                cv.rectangle(
                    im,
                    tuple(np.array(c) - [d, minor]),
                    tuple(np.array(c) + [d, minor]),
                    42,
                    int(d * 0.21),
                )
            gray = np.clip(
                im.astype(float) + rng.normal(0, 4, im.shape), 0, 255
            ).astype(np.uint8)
            s = {
                "frame": i,
                "image": cv.cvtColor(gray, cv.COLOR_GRAY2BGR),
                "bbox": [0, 0, 480, 340],
            }
            rows = rings(s)
            if rows:
                allerrs.append(
                    np.max(
                        abs(
                            np.array([r["value"] for r in rows])
                            - 2
                            * np.array(
                                [d, minor, round(width * d), round(width * minor)]
                            )
                        )
                    )
                )
        print(
            kind,
            len(allerrs),
            np.round(np.percentile(allerrs, [50, 95, 100]), 3) if allerrs else "",
        )
        if kind in ("ring", "contrast", "clutter"):
            assert len(allerrs) == 20 and max(allerrs) < 3, kind
        else:
            assert not allerrs, kind


def suite():
    for angle in (0, 26, 57, 90, 134, 167):
        for kind in ("ring", "attachment"):
            s = scene(kind, angle)
            rows = rings(s)
            print(kind, angle, [round(row["value"], 2) for row in rows])
            assert len(rows) == 4
            assert all(
                row["unit"] == "px" and row["scope"] == "image_contour" for row in rows
            )
            assert all(not row["conditional"] and row["coverage"] > 0.6 for row in rows)
            np.testing.assert_allclose(
                [r["value"] for r in rows], [216, 160, 170, 126], atol=3
            )
    for kind in ("blank", "square", "disk", "partial", "clip", "checker"):
        assert rings(scene(kind)) == [], kind
    s = scene()
    cal = {
        "H": [[0.05, 0, 0], [0, 0.05, 0], [0, 0, 1]],
        "valid": True,
        "hull_px": [[40, 50], [640, 50], [640, 395], [40, 395]],
    }
    s["calibration"] = cal
    rows = rings(s)
    json.dumps(rows, allow_nan=False)
    assert all(
        row["unit"] == "mm"
        and row["scope"] == "board_projection"
        and not row["conditional"]
        for row in rows
    )
    np.testing.assert_allclose(
        [row["value"] for row in rows], [10.8, 8.0, 8.5, 6.3], atol=0.15
    )
    for row in rows:
        a, b = image_to_plane(cal, np.asarray(row["endpoints"]))
        assert abs(np.linalg.norm(a - b) - row["value"]) < 1e-4
        if row["feature"].endswith("major"):
            rim = np.asarray(row["ellipse_px"])
            assert rim.shape == (64, 2)
            np.testing.assert_allclose(rim[[48, 16]], row["endpoints"])
    # True homography: projected ellipse axes cannot use a scalar pixel pitch.
    cal["H"] = [[0.054, 0.009, -4], [0.001, 0.053, -7], [0.00056, -0.00013, 1]]
    perspective = rings(s)
    assert len(perspective) == 4
    for row in perspective:
        a, b = image_to_plane(cal, np.asarray(row["endpoints"]))
        assert abs(np.linalg.norm(a - b) - row["value"]) < 1e-4
    original = image_to_plane(cal, np.asarray(rows[0]["ellipse_px"]))
    diam = cv.fitEllipse(original.astype(np.float32))[1]
    np.testing.assert_allclose(
        [r["value"] for r in perspective[:2]], diam[::-1], atol=0.08
    )
    cal["source"] = "optical_flow"
    assert rings(s)[0]["unit"] == "px"
    cal["source"] = "charuco"
    H = cal.pop("H")
    assert rings(s)[0]["unit"] == "px"
    cal["H"] = np.zeros((3, 3)).tolist()
    assert rings(s)[0]["unit"] == "px"
    cal["H"] = H
    cal["valid"] = False
    assert rings(s)[0]["unit"] == "px"
    cal["nominal"] = True
    assert rings(s)[0]["scope"] == "board_projection" and not rings(s)[0]["pixel_check"]
    cal["hull_px"] = [[0, 0], [100, 0], [100, 20], [0, 20]]
    assert rings(s)[0]["unit"] == "px"
    if "--varied" in sys.argv:
        varied_scenes()
    print("PASS")


if __name__ == "__main__":
    suite()
