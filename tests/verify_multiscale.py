"""Synthetic board, independent check split, conflicting ruler and bad duplicates."""

import sys
from pathlib import Path
import tempfile
import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from multiscale import board_map, multiple
from eyes10 import save
import eyes11


def reject(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("Expected refusal")


ar = cv.aruco
board = ar.CharucoBoard((7, 10), 24, 16, ar.getPredefinedDictionary(ar.DICT_4X4_50))
im = board.generateImage((700, 1000))
im = cv.copyMakeBorder(im, 60, 60, 60, 60, cv.BORDER_CONSTANT, value=255)
f, info = board_map(im, {})
assert len(info["lines"]) > 2 and set(info["check_ids"]).isdisjoint(info["used_ids"])
assert (
    abs(np.linalg.norm(np.diff(f(np.array([[160, 160], [360, 160]]), 0), axis=0)) - 48)
    < 0.1
)
reject(lambda: board_map(im * 0, {}))
reject(lambda: board_map(im, {"limit_px": 1e-9}))
a = dict(a=[10, 80], b=[110, 80], mm=20)
b = dict(a=[10, 180], b=[210, 180], mm=40)
c = dict(a=[20, 90], b=[220, 90], mm=30)
assert multiple(im, [a, b])[1]["scale_px_per_mm"] == 5
assert multiple(im, [a, b, c])[1]["accepted"] == [True, True, False]
reject(lambda: multiple(im, [a, c]))
reject(lambda: multiple(im, [a, dict(a=a["b"], b=a["a"], mm=20)]))
with tempfile.TemporaryDirectory() as td:
    t = Path(td)
    eyes11.ROOT = t
    im[460:650, 310:510] = 0
    im[460:650, 260:310] = 255
    im[460:650, 510:560] = 255
    o = dict(
        views=[dict(path=save(t, "test.png", im))],
        features=[dict(id="width", a=[310, 550], b=[510, 550])],
    )

    def run(**kw):
        return eyes11.run("fit2d", dict(o, **kw))

    assert abs(run(charuco={})["rows"][0]["estimate_mm"] - 48) < 0.1
    assert abs(run(references=[a, b])["rows"][0]["estimate_mm"] - 40) < 0.1
    reject(lambda: run(charuco={}, references=[a, b]))
    out = run(charuco=dict(limit_px=1e-9, diagnostic=True))
    assert out["issues"] and out["rows"][0]["calibration_status"] == "failed"
    print("Board, holdout, diagnostic, scale consensus and rejection checks passed")
