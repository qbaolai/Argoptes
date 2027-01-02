"""Known 2-D angles and counterexamples. No physical angle claim."""

import json
import sys
from pathlib import Path

import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from video_axes import axes
from video_metric import board


def check(image, poly, calibration=None):
    out = axes({"image": image, "polygon": poly, "calibration": calibration})
    json.dumps(out, allow_nan=False)
    assert out["scope"] == "image_only"
    return out


def scene(alpha, beta, width=24, background=None):
    if background is None:
        image = np.full((800, 900, 3), 232, "uint8")
    else:
        image = background.copy()
    mask = np.zeros(image.shape[:2], "uint8")
    pivot = np.array(image.shape[1::-1]) // 2
    for i, angle in enumerate((alpha, beta)):
        theta = np.deg2rad(angle)
        d = np.array([np.cos(theta), np.sin(theta)])
        n = d[::-1] * [1, -1]
        q = (
            pivot
            + np.outer([0, 0, 300, 300], d)
            + np.outer([-1, 1, 1, -1], n) * width * 0.5
        )
        q = np.rint(q).astype("i")
        cv.fillConvexPoly(image, q, (128, 80 + 20 * i, 20), cv.LINE_AA)
        cv.fillConvexPoly(mask, q, 255)
    cv.circle(image, pivot, round(width * 0.68), (50, 60, 20), -1, cv.LINE_AA)
    cv.circle(mask, pivot, round(width * 0.68), 255, -1)
    poly = cv.findContours(mask, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)[0][0][:, 0]
    return image, poly, pivot


template = cv.aruco.CharucoBoard(
    (7, 10), 24, 16, cv.aruco.getPredefinedDictionary(cv.aruco.DICT_4X4_50)
)
raw = cv.cvtColor(template.generateImage((840, 1200)), cv.COLOR_GRAY2BGR)
outer = [[0, 0], [839, 0], [839, 1199], [0, 1199]]

assert check(raw, outer, board(raw, {}))["status"] == "insufficient"
assert check(raw, outer)["status"] == "insufficient"
im, roi, _ = scene(0, 30)
unknown = axes(
    {"image": im, "polygon": roi, "grid": True, "markers": 1, "calibration": None}
)
assert "UNREGISTERED_GRID" in unknown["warnings"] and not unknown["angles"]
negative = np.zeros_like(raw)
assert not check(negative, outer)["segments"]
cv.circle(negative, (400, 560), 220, (240, 240, 240), 14)
assert not check(negative, outer)["segments"]
parallel = np.zeros_like(raw)
for y in [300, 510]:
    cv.rectangle(parallel, (100, y), (740, y + 40), (220, 100, 100), -1)
result = check(parallel, outer)
assert len(result["segments"]) == 2 and not result["angles"]
assert not check(parallel, [[30, 375], [800, 375], [800, 460], [30, 460]])["segments"]
cross = np.zeros_like(raw)
cv.rectangle(cross, (40, 580), (800, 620), (210, 210, 210), -1)
cv.rectangle(cross, (400, 210), (440, 990), (210, 210, 210), -1)
assert not check(cross, outer)["angles"]
errors = []
for turn in range(30, 151, 15):
    for direction in (0, 20, 65, 105, 155):
        image, poly, pivot = scene(direction, direction + turn)
        out = check(image, poly)
        assert out["status"] == "hypothesis" and len(out["segments"]) == 2
        for seg in out["segments"]:
            assert len(seg["support_px"]) == 2
            assert abs(seg["separation_px"] - 24) < 3
            assert 0 <= seg["angle_deg"] < 180
        assert len(out["angles"]) == 1
        pair = out["angles"][0]
        assert not pair["outside_roi"]
        assert np.linalg.norm(pivot - pair["intersection_px"]) < 3
        errors.append(abs(pair["angle_deg"] - min(turn, 180 - turn)))
assert max(errors) < 0.3
for turn in (30, 45, 60, 90):
    image, poly, pivot = scene(12, 12 + turn, background=raw)
    out = check(image, poly, board(image, {}))
    assert len(out["segments"]) == 2 and len(out["angles"]) == 1
    assert abs(out["angles"][0]["angle_deg"] - turn) < 0.4
print(
    f"Axes PASS. {len(errors)} clean pairs, acute angle max error {max(errors):.4f} deg. Four C01 pairs, blank, circle, crossing, parallel, ROI and board negatives checked."
)
