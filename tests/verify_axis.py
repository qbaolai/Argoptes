"""Standalone numerical checks, no camera or CAD required."""

import sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from axis_measure import measure, combine


def run():
    def case(k):
        def px(t):
            return 800 - 12 * t / (1 + k * t)

        return dict(id=k, ticks=px(np.arange(8) * 10), step_mm=10, ends=[px(8), px(68)])

    for k in [0, 0.001, -0.001, 0.003]:
        r = measure(case(k))
        assert abs(r["estimate_mm"] - 60) < 1e-7
    v = case(0)
    assert (
        abs(measure(dict(v, support_mm_from_first_tick=70))["estimate_mm"] - 62) < 1e-7
    )
    assert abs(measure(dict(v, depth_ratio=0.95))["estimate_mm"] - 57) < 1e-7
    assert (
        abs(
            combine(dict(views=[v, case(0.001), dict(case(0.002), ends=[800, 700])]))[
                "median_mm"
            ]
            - 60
        )
        < 1e-7
    )
    for ticks in [[0, 1, 1], [0, 1, 3, 4, 5], [0, np.nan, 2]]:
        try:
            measure(dict(v, ticks=ticks))
        except ValueError:
            continue
        raise AssertionError(ticks)
    print("Axis checks passed")


if __name__ == "__main__":
    run()
