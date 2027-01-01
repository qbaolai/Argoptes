"""Checks on numbered ruler controls, aliases, row choice and inferred pitch."""

import hashlib
import json
import sys
import tempfile
from pathlib import Path

import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import eyes11
from graduations import detect


def scene(kind, angle=0):
    canvas = np.full((820, 1600, 3), 233, np.uint8)

    def pixel(index):
        return 799 + 12.8 * index / (1 + 0.0014 * index)

    for j in range(-51, 52):
        if kind == "alias" and j % 2:
            continue
        height = 42 if j % 10 == 0 else 32 if j % 5 == 0 else 24
        if kind == "comb":
            height = 28
        x = round(pixel(j))
        c = 221 if kind == "weak" and j % 2 else 25
        cv.rectangle(canvas, (x - 2, 296), (x + 2, 296 + height), (c,) * 3, -1)
    if kind == "double":
        for j in range(-59, 60):
            x = 799 + 11 * j
            cv.rectangle(canvas, (x - 2, 417), (x + 2, 448), (25,) * 3, -1)
    M = cv.getRotationMatrix2D((800, 410), angle, 1)
    if angle:
        canvas = cv.warpAffine(canvas, M, (1600, 820), borderMode=cv.BORDER_REPLICATE)

    def line(a, b):
        return {
            "a": (M @ [pixel(a), 296, 1]).tolist(),
            "b": (M @ [pixel(b), 296, 1]).tolist(),
            "mm": abs(b - a) * 0.5,
        }

    return canvas, line


def fail(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("Expected invalid input to be rejected")


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    eyes11.ROOT = root

    def inspect(
        kind,
        angle=0,
        pitch=0.5,
        controls=((-42, -12),),
        queries=((8, 35),),
        roi=None,
        expected="PITCH_PLAUSIBLE",
    ):
        im, line = scene(kind, angle)
        path = root / (kind + str(angle) + ".png")
        assert cv.imwrite(str(path), im)
        view = {
            "path": str(path),
            "numbered_spans": [line(*s) for s in controls],
            "segments": [line(*s) for s in queries],
        }
        if pitch is not None:
            view["tick_mm"] = pitch
        if roi is not None:
            view["ruler_roi"] = roi
        report = eyes11.run("ruler", {"views": [view]})
        assert report["status"] == "review"
        path = Path(report["report"])
        for name, digest in report["output_sha256"].items():
            assert (
                hashlib.sha256((path.parent / name).read_bytes()).hexdigest() == digest
            )
        cal = json.loads(path.read_text(encoding="utf8"))["result"]["scale"]
        assert cal["decision"]["reason"] == expected, cal["decision"]
        if expected != "PITCH_PLAUSIBLE":
            assert cal["decision"]["scope"] == "none" and all(
                "conditional_mm" not in s for s in cal["segments"]
            )
        return cal

    for angle in [0, -17, 22]:
        c = inspect("plain", angle=angle)
        assert abs(c["segments"][0]["conditional_mm"] - 13.5) < 0.05
        assert not c["independent_physical_validation"]
        assert c["decision"]["scope"] == "ruler_axis_only"
        assert len(c["row_hypotheses"]) == 1
        # Supplying mm on a requested segment must not create a control.
        inspect("plain", angle=angle, controls=(), expected="NEED_NUMBERED_SPAN")
        inspect("alias", angle=angle, expected="SCALE_CONFLICT")
        inspect("plain", angle=angle, pitch=1.0, expected="SCALE_CONFLICT")
        weak = inspect("weak", angle=angle, controls=(), expected="WEAK_HALF_TICKS")
        assert weak["midphase"]["support_fraction"] > 0.7
        # The endpoints count whole tick intervals. The second span is
        # spatially disjoint from the first and the query is kept separate.
        inferred = inspect(
            "plain",
            angle=angle,
            pitch=None,
            controls=((-46, -23), (-13, 11)),
            queries=((16, 40),),
        )
        assert inferred["tick_mm"] == 0.5 and inferred["fit_intervals"] == 23
        assert abs(inferred["segments"][0]["conditional_mm"] - 12) < 0.05
        assert [v["role"] for v in inferred["numbered_spans"]] == ["fit", "check"]

    inspect("comb", controls=(), expected="NEED_NUMBERED_SPAN")
    inspect("plain", controls=((0, 9),), expected="SHORT_CONTROL")
    inspect(
        "plain", pitch=None, controls=((-31, -7), (-7, -31)), expected="REUSED_CONTROL"
    )
    inspect(
        "plain", pitch=None, controls=((-31, -7), (-8, 15)), expected="REUSED_CONTROL"
    )
    inspect(
        "plain",
        pitch=None,
        controls=((-42, -12), (4, 37.42)),
        expected="AMBIGUOUS_COUNT",
    )
    reused = inspect("plain", queries=((-12, -42), (-12, 0), (8, 35)))
    assert [s.get("conditional_mm") is None for s in reused["segments"]] == [
        True,
        True,
        False,
    ]
    assert reused["segments"][0]["reason"] == "REUSED_ENDPOINT"
    multiple = inspect("double", controls=(), queries=(), expected="MULTIPLE_ROWS")
    assert len(multiple["row_hypotheses"]) == 2
    selected = inspect("double", roi=[45, 260, 1500, 106])
    assert abs(selected["segments"][0]["conditional_mm"] - 13.5) < 0.05
    assert np.allclose(selected["origin"][1], 296, atol=2)
    for invalid in (
        [0, 0, 800],
        [-1, 2, 100, 200],
        [True, 0, 800, 400],
        [0, 0, 2000, 450],
    ):
        fail(lambda roi=invalid: detect(scene("plain")[0], 0.5, roi))
    fail(lambda: inspect("plain", pitch=None))
    fail(lambda: inspect("plain", pitch=True))
    fail(lambda: inspect("plain", pitch=float("nan")))
    fail(lambda: inspect("plain", controls=((5, 5),)))
    print(
        "Ruler controls, weak ticks, row ambiguity, inferred pitch, ROI and legacy raw values passed"
    )
