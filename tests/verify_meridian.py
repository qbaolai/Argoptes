"""Analytic bottle silhouette with an exact quadratic fillet and square pixels."""

import sys
from pathlib import Path
import tempfile
import numpy as np
import cv2

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from meridian import meridian


def test():
    with tempfile.TemporaryDirectory() as folder:
        views = []
        for i, c in enumerate([220, 250]):
            y, x = np.indices((720, 500))
            radius = np.where(
                y < 250, 26, np.maximum(26, 100 - 2 * np.maximum(340 - y, 0) ** 2 / 100)
            )
            mask = (abs(x - c) <= radius) & (y >= 70) & (y <= 670)
            p = Path(folder) / f"{i}.png"
            cv2.imencode(".png", mask.astype("uint8") * 255)[1].tofile(str(p))
            views.append(
                dict(
                    path=str(p),
                    id=i,
                    group="test",
                    tip=[c, 70, 26],
                    body=[c, 480, 100],
                    transition_y=322,
                    ticks_xy=[[40, 70 + 100 * j] for j in range(7)],
                    step_mm=10,
                    support_mm_from_first_tick=60,
                )
            )
        r = meridian(dict(views=views))
        heights = r["groups"]["test"]["models"]["ruler"]["median_mm"]
        expected = (670 - (340 - 100 * np.sqrt(0.05 / 2))) / 10
        assert abs(heights[0] - 60) < 0.12 and abs(heights[7] - expected) < 0.25, (
            heights
        )
        assert len(r["groups"]["test"]["models"]["ruler"]["omit_one_mm"]) == 2
        for bad in [
            dict(views=[views[0], dict(views[0], id=3)]),
            dict(views=[dict(views[0], transition_y=800)]),
        ]:
            try:
                meridian(bad)
            except ValueError:
                continue
            raise AssertionError("Invalid input accepted")
        print("Meridian checks passed", heights[0], heights[7], expected)


if __name__ == "__main__":
    test()
