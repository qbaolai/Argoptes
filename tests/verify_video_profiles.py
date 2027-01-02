"""Fast raster checks for the conservative subpixel silhouette exception."""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import video_metric as vm

OPTIONS = {"verified_plane": True, "print_verified": True}
SCALE = 0.6  # mm/px. The ordinary one-pixel bound exceeds ±0.5 mm.


def plate(i, shift, length=60.0, scale=SCALE):
    """Analytic pixel-area coverage of a 60 x 24 mm dark plate."""
    x, y = 35.5 + shift, 36.5
    right, bottom = x + length / scale, y + 24 / scale
    polygon = [[x, y], [right, y], [right, bottom], [x, bottom]]

    def coverage(n, a, b):
        grid = np.arange(n)
        return np.clip(np.minimum(grid + 0.5, b) - np.maximum(grid - 0.5, a), 0, 1)

    fraction = coverage(128, y, bottom)[:, None] * coverage(216, x, right)
    luma = np.rint(224 - 160 * fraction).astype(np.uint8)
    return {
        "frame": i,
        "time_s": i / 12,
        "image": np.repeat(luma[:, :, None], 3, axis=2),
        "native_refined": True,
        "color": [64, 64, 64],
        "polygon": polygon,
        "calibration": {
            "H": np.diag([scale, scale, 1.0]).tolist(),
            "source": "charuco",
            "valid": True,
            "holdout_mm": 0.08,
            "fit_max_mm": 0.1,
            "hull_px": [[2, 2], [212, 2], [212, 124], [2, 124]],
        },
    }


def side(luma, radius=0.95):
    """72 exact scan lines at 10 px/mm through a vertical edge at x=19.5."""
    centers = np.column_stack((np.full(72, 1.95), np.arange(2, 74) * 0.1))
    return vm._side(
        np.repeat(luma[:, :, None], 3, axis=2),
        {"H": np.diag([0.1, 0.1, 1]).tolist()},
        centers,
        np.array([1.0, 0.0]),
        np.float32([[0.114, 0.587, 0.299]]),
        True,
        radius,
    )


def check_side():
    plate_edge = np.full((76, 40), 224, np.uint8)
    plate_edge[:, :20] = 64
    for image in (plate_edge, 255 - plate_edge):
        stats = side(image)
        assert stats["samples"] == 72
        assert abs(stats["offset_mm"]) < 0.005 and stats["mad_mm"] < 0.005
        assert 0 < stats["threshold_mm"] < 0.05 and stats["block_mm"] < 0.005
    assert side(np.full_like(plate_edge, 100)) is None
    noise = np.random.default_rng(39071).integers(
        0, 256, plate_edge.shape, dtype=np.uint8
    )
    assert side(noise) is None
    busy = plate_edge.copy()
    busy[:, 23:25] = 42  # Extra printed edge across every profile.
    assert side(busy) is None
    short = side(plate_edge, 0.62)
    assert short and "threshold_mm" not in short
    assert vm._profile_check([short] * 4, SCALE) is None
    # Valid crossings concentrated in two spatial blocks cannot relax resolution.
    sparse = plate_edge.copy()
    sparse[20:56] = 160
    stats = side(sparse)
    assert stats["samples"] == 36 and "threshold_mm" not in stats
    assert vm._profile_check([stats] * 4, SCALE) is None
    # Neither a large spatial excursion nor a weak threshold crossing is
    # averaged away when combining the two opposite sides.
    edge = side(plate_edge)
    sides = [{**edge, "axis": axis} for axis in (0, 0, 1, 1)]
    for field in ("threshold_mm", "block_mm", "p85_mm"):
        poor = {**sides[0], field: 0.36}
        assert vm._profile_check([poor, *sides[1:]], SCALE) > 0.5


def run(frames, **options):
    result = vm.measure(frames, OPTIONS | options)
    json.dumps(result, allow_nan=False)
    return result


def withheld(frames, sensitivity=SCALE, **options):
    out = run(frames, **options)
    assert not out["conditional_observations"]
    assert "WEAK_CONTOUR_RESOLUTION" in out["warnings"]
    mm = [r for r in out["measurements"] if r["unit"] == "mm"]
    assert len(mm) == len(frames) * 2
    for r in mm:
        assert r["scope"] == "board_projection" and not r["conditional"]
        assert np.isclose(r["sensitivity_mm"], sensitivity)
        assert "support_frames" not in r
    return out


def check_repeatability():
    frames = [plate(i, x) for i, x in enumerate([0.0, 0.25, 0.50])]
    out = run(frames[::-1])
    assert len(out["conditional_observations"]) == 6
    for g in out["geometry"]:
        assert g["estimator"] == "luma_midpoint" and g["profile_required"]
        assert g["profile_sensitivity_mm"] >= 2 * SCALE / np.sqrt(12) - 1e-6
    for row in out["conditional_observations"]:
        assert row["scope"] == "verified_plane"
        assert row["sensitivity_model"] == "repeated_luma"
        assert row["support_frames"] == [0, 1, 2]
        assert row["sensitivity_mm"] <= 0.5 < row["pixel_sensitivity_mm"]
        assert abs(row["value"] - {"length": 60, "width": 24}[row["feature"]]) < 0.05

    withheld(frames[:1])
    withheld(frames[:2])
    withheld([plate(i, i) for i in range(3)])  # Different pixels, same phase.
    wrapped = withheld([plate(i, x) for i, x in enumerate([0.47, 0.50, 0.53])])
    assert all(g["profile_required"] for g in wrapped["geometry"])
    # Times may be absent for stills or duplicated by a faulty source clock.
    withheld([plate(i, x) for i, x in enumerate([0, 0.5, 0.5])])
    for t in (
        None,
        frames[0]["time_s"],
        (frames[1]["time_s"] + frames[0]["time_s"]) / 2,
    ):
        withheld([*frames[:2], {**frames[2], "time_s": t}])

    # The repeated-profile span guard is tighter than the ordinary 0.5 mm check.
    spread = withheld([*frames[:2], plate(2, 0.35, length=60.35)])
    assert all(g["profile_required"] for g in spread["geometry"])
    assert 0.2 < max(c["range_mm"] for c in spread["constraints"]) < 0.5
    assert "PROJECTION_SPREAD" not in spread["warnings"]

    # A failed reference in one of the only three views cannot lend support.
    failed = {
        **frames[2],
        "calibration": {**frames[2]["calibration"], "holdout_mm": 0.8},
    }
    withheld([*frames[:2], failed])


def check_pixel_model():
    frames = [plate(i, x) for i, x in enumerate([0.0, 0.25, 0.50])]
    withheld(frames, moving=True)
    withheld(frames, limit_mm=0.45)
    withheld(frames, sd_px=0.5)
    withheld(frames, sensitivity=0.72, sd_px=0.6)
    # Even a perfect edge cannot bypass the hard cap on the original pixel bound.
    low = withheld(
        [plate(i, shift, scale=0.8) for i, shift in enumerate([0, 0.25, 0.50])],
        sensitivity=0.8,
    )
    assert not any(g.get("profile_required") for g in low["geometry"])
    # Adequate pixel resolution still needs only a single independently checked view.
    sharp = plate(3, 0, scale=0.4)
    override = run(frames[:1], sd_px=0.4)
    for out in [run([sharp]), override, run([*frames[:1], sharp])]:
        assert len(out["conditional_observations"]) == 2
        assert all("support_frames" not in r for r in out["conditional_observations"])
    assert np.isclose(override["conditional_observations"][0]["sensitivity_mm"], 0.48)


if __name__ == "__main__":
    check_side()
    check_repeatability()
    check_pixel_model()
    print("PASS edge profiles, temporal repeatability and conservative fallback")
