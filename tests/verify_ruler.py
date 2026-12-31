"""Ruler detection, conditional camera geometry and evidence checks."""

import sys
import tempfile
from pathlib import Path

import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import eyes11
from graduations import detect, pose
from rangefit import matrix


def scene(angle):
    im = np.full((1000, 1400, 3), 235, "uint8")
    for j in range(-40, 41):
        if j in (-23, 19):
            continue
        x = round(700 + 14 * j / (1 + 0.002 * j))
        cv.rectangle(
            im,
            (x - 2, 420),
            (x + 2, 420 + (65 if j % 10 == 0 else 30)),
            (10, 10, 10),
            -1,
        )
    M = cv.getRotationMatrix2D((700, 500), angle, 1)
    return cv.warpAffine(im, M, (1400, 1000), borderValue=(235, 235, 235))


def rejected(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("Expected rejection")


with tempfile.TemporaryDirectory() as folder:
    eyes11.ROOT = Path(folder)
    for degree in (0, 23, 90, 135):
        c = detect(scene(degree), 1)
        assert c["count"] >= 65 and abs(abs(c["gradient"]) - 0.002) < 0.0002
        assert c["projective_rms_px"] < 0.5 and c["linear_rms_px"] > 4
    rejected(lambda: detect(np.zeros((300, 500, 3), "uint8"), 1))
    rejected(lambda: detect(scene(0), 0))
    path = str(Path(folder) / "test.png")
    cv.imwrite(path, scene(0))
    view = {
        "path": path,
        "tick_mm": 1,
        "segments": [{"a": [700 - 280 / 0.96, 420], "b": [700 + 280 / 1.04, 420]}],
    }
    result = eyes11.run("ruler", {"views": [view]})
    assert abs(result["scale"]["segments"][0]["mm"] - 40) < 0.08
    assert set(result["output_sha256"]) == {"map1.png", "ticks1.csv"}
    view["segments"][0]["a"] = [20, 20]
    rejected(lambda: eyes11.run("ruler", {"views": [view]}))
    K = matrix(1400, 1000, 1000)
    angle = 0.35
    axis = np.array([np.cos(angle), 0, np.sin(angle)])
    cal = {
        "origin": K[:2, 2],
        "direction": [1, 0],
        "scale_px_per_mm": 10 * axis[0],
        "gradient": axis[2] / 100,
    }
    R, C, mode = pose(cal, K, 2)
    assert np.allclose(R[:, 0], axis) and abs(C[2] + 100 * axis[0] + 2) < 1e-6
    cal.update(
        origin=[699.5, 499.5],
        gradient=0,
        scale_px_per_mm=10,
        rings=[((x, 600), (90, 90), 0) for x in [300, 500, 900, 1100]],
    )
    assert pose(cal, K, 0)[2] == "circle consensus"
    print("P2 ruler checks passed")
