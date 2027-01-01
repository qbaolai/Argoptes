"""Display-layer checks independent of Tk, the current locale and the camera."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from studio_hints import friendly, warning


def run():
    unknown = [
        "",
        "   ",
        "saved a file",
        "Saved for later",
        "off_axis_extra",
        "Cảnh báo mới • 18,3 mm",
        "A backend error with outside_marks in its text",
        "Webcam • Unknown sensor warning",
        "No image with that name",
    ]
    flags = [
        "outside_marks",
        "off_axis",
        "outside_plane",
        "far_from_ruler",
        "scale_drift",
        "only_three_marks",
        "verify_cm",
        "coplanarity_unknown",
        "uncorrected_lens",
        "estimated_plane",
        "partial_arc",
        "uniform_scale_only",
        "need_planar_reference",
    ]
    for vi in (False, True):
        for raw in unknown:
            assert friendly(raw, vi) == raw and warning(raw, vi) == raw
        for code in flags:
            text = warning(code, vi)
            assert text and "_" not in text and text == friendly(code, vi)
            assert text != warning(code, not vi)
        assert warning("outside anchors, remeasure", vi) == warning("outside_marks", vi)
        for template, values in [
            ("At least eight usable grid views required. Found 5", ["5", "8"]),
            (
                "Pick 4 consecutive marks. Enter mm per interval. Results are projected along the ruler.",
                ["4", "mm"],
            ),
            (
                "5 anchors • 31 ticks • -82.6° • axial only. Verify each yellow interval is 10 mm.",
                ["5", "31", "-82.6°", "10 mm"],
            ),
            (
                "Axial projection • projective • variation 12.6% • cross-check 0.037 mm",
                ["12.6%", "0.037 mm"],
            ),
            (
                "Axial projection • affine • variation 0.5% • use 4–5 marks for cross-checking",
                ["0.5%", "4–5"],
            ),
            ("Line -13.42° • 47 points", ["-13.42°", "47"]),
            ("Median 57.123 mm • spread 0.031 mm • review", ["57.123 mm", "0.031 mm"]),
            ("STL within 3 px: 48.1% • red = distant • shape only", ["3 px", "48.1%"]),
        ]:
            text = friendly(template, vi)
            assert all(s in text for s in values), text
            if vi:
                assert text != template
        original = r"E:\Ví dụ\ảnh 24.2 • a.png"
        for prefix in (
            "Saved ",
            "Recording saved to ",
            "X only • ",
            "Plane • ",
            "Saved DXF + CSV • ",
        ):
            assert friendly(prefix + original, vi).endswith(original)
        edge = friendly(
            "Along ruler • Check edge • 26.50 mm   off axis, projection only, outside anchors, remeasure, only three marks",
            vi,
        )
        assert "26.50 mm" in edge
        for key in ("off_axis", "outside_marks", "only_three_marks"):
            assert warning(key, vi) in edge
        arc = friendly(
            "20.44 × 20.02 px • cung 82% • partial_arc, need_planar_reference", vi
        )
        assert "20.44 × 20.02 px" in arc and "82%" in arc
        assert (
            warning("partial_arc", vi) in arc
            and warning("need_planar_reference", vi) in arc
        )
        assert ("cung" in arc.lower()) == vi
        for raw in (
            "could not convert string to float: 'abc'",
            'expected floating-point number but got ""',
        ):
            assert "12.5" in friendly(raw, vi)
        assert "4" in friendly("invalid literal for int() with base 10: 'abc'", vi)
        tips = [
            "Stabilize camera and refocus",
            "Increase diffuse lighting",
            "Reduce glare or change light angle",
            "Move closer for detail",
        ]
        panel = friendly(" • ".join(tips), vi)
        stream = friendly("● Recording • " + " ".join(tips), vi)
        assert stream.startswith("● ") and stream.endswith(panel)
        assert all(friendly(tip, vi) in stream for tip in tips)
    for raw, key in [
        ("Select two calibration marks first.", "mm"),
        ("Spacing must be positive.", "0 mm"),
        (
            "Cannot verify three cm marks. Select the full strip or use 4–5 anchors.",
            "4–5",
        ),
        ("Weak or ambiguous edge. Zoom and pick manually.", "Phóng to"),
        ("Camera plane requires at least four cm marks.", "4"),
        ("Axial calibration only. Transverse measurements are invalid.", "dọc"),
        (
            "Check ruler plane and four anchors. Capture side and bottom views.",
            "Kiểm tra tỉ lệ",
        ),
        (
            "Two independent images required with one matching measurement each, aligned and within anchors.",
            "2 ảnh",
        ),
        ("Undistort once before measuring. Save and reopen if needed.", "một lần"),
        (
            "Camera live. Keep the ruler coplanar and select Snap or Record.",
            "mặt phẳng",
        ),
    ]:
        assert key in friendly(raw, True), raw
        assert friendly(raw, False) != friendly(raw, True)
    print(
        "Bilingual Studio messages, warning codes, file paths, quality and quantitative results passed"
    )


if __name__ == "__main__":
    run()
