"""RC18. Geometry-only validation of full-ring center hypotheses."""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from bolt_layout import infer_layout

CENTER = [17.5, -9.8]


def polygon(n=8, rotation=0, stretch=1, arc=360):
    angle = np.deg2rad(rotation + np.arange(n) * arc / n)
    return CENTER + 40 * np.column_stack((np.cos(angle), stretch * np.sin(angle)))


def features(xy):
    return [
        {"id": f"H{i}", "center_mm": p.tolist(), "diameter_mm": 3.0}
        for i, p in enumerate(xy)
    ]


def refit_check(points, result):
    """Refit the remaining stations for each held-out ID independently."""
    xy = np.array([points[int(key[1:])] for key in result["ordered_ids"]])
    n = len(xy)
    z = xy[:, 0] + 1j * xy[:, 1]
    angle = np.deg2rad(result["phase_deg"] + np.arange(n) * result["pitch_deg"])
    design = np.column_stack((np.ones(n), np.cos(angle) + 1j * np.sin(angle)))
    model = complex(*result["center_mm"]) + result["pcd_mm"] * design[:, 1] / 2
    for k, station in enumerate(result["stations"]):
        keep = np.arange(n) != k
        coef = np.linalg.lstsq(design[keep], z[keep], rcond=None)[0]
        loo = abs(z[k] - design[k] @ coef)
        assert abs(loo - station["loo_error_mm"]) < 1e-10
        assert abs(complex(*station["expected_mm"]) - model[k]) < 1e-10
        assert abs(abs(z[k] - model[k]) - station["error_mm"]) < 1e-10


def main():
    rng = np.random.default_rng(718)
    pcd, raw, centers = [], [], []
    for n in range(5, 13):
        for trial in range(50):
            xy = polygon(n, rng.uniform(-360, 360))
            xy += rng.normal(0, 0.02, xy.shape)
            rows = features(xy)
            rng.shuffle(rows)
            result = infer_layout(rows, 0.15)
            json.dumps(result, allow_nan=False)
            assert result["status"] == "candidate", result
            assert set(result["ordered_ids"]) == {row["id"] for row in rows}
            assert result["station_count"] == n
            assert 0 <= result["phase_deg"] < result["pitch_deg"]
            if trial == 0:
                refit_check(xy, result)
            centers.append(np.linalg.norm(np.subtract(result["center_mm"], CENTER)))
            pcd.append(abs(result["pcd_mm"] - 80))
            raw.append(abs(np.ptp(xy, axis=0).mean() - 80))
    assert np.max(pcd) < 0.08 and np.max(centers) < 0.05
    print(
        f"{len(pcd)} candidates. Mean absolute errors (mm): center {np.mean(centers):.5f}, PCD {np.mean(pcd):.5f}, bounding box {np.mean(raw):.5f}"
    )
    refused = 0
    for n in range(6, 13):
        for rotation in (0, 16, 91, -76, 180):
            xy = polygon(n, rotation)
            shifted = xy.copy()
            shifted[1] += [0.8, 0]
            negatives = [
                xy[1:],
                polygon(n, rotation, arc=275),
                polygon(n, rotation, stretch=0.99),
                polygon(n, rotation, stretch=0.9),
                shifted,
                np.vstack([xy, CENTER]),
                np.vstack([xy, xy[-1]]),
            ]
            for bad in negatives:
                result = infer_layout(features(bad), 100)
                assert result["status"] == "unresolved", result
                refused += 1
    print(f"{refused} rejected geometric counterexamples under loose caller limit")
    xy = polygon()
    exact = infer_layout(features(xy), 0.001)
    assert abs(exact["phase_deg"]) < 1e-9
    refit_check(xy, exact)
    xy[0, 0] += 0.18
    assert infer_layout(features(xy), 0.15)["reason"] == "PREDICTION_ERROR"
    assert infer_layout(features(xy), 0.20)["status"] == "candidate"
    for limit in (0, -1, float("inf"), float("nan"), None, True):
        assert infer_layout(features(xy), limit)["status"] == "unresolved"
    for key, value in (
        ("id", "H1"),
        ("diameter_mm", -1),
        ("diameter_mm", 80),
        ("center_mm", [0, float("nan")]),
    ):
        rows = features(xy)
        rows[0][key] = value
        assert infer_layout(rows, 0.2)["status"] == "unresolved"
    assert infer_layout(features(xy[:4]), 0.2)["status"] == "unresolved"
    # Decimation by a common factor is unidentifiable from centers alone.
    alias = infer_layout(features(polygon(12)[::2]), 0.2)
    assert alias["station_count"] == len(alias["stations"]) == 6


if __name__ == "__main__":
    main()
