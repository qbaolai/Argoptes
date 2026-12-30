"""Seeded pinhole and uncertainty benchmarks plus real marker decoding."""

import sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import cv2 as cv
import numpy as np
from constraints import network, probe, focal

rng = np.random.default_rng(17)
errors = []
for _ in range(1000):
    f = rng.uniform(700, 2500)
    rot = cv.Rodrigues(rng.uniform(0.4, 1.1, 3))[0]
    if min(abs(rot[2])) < 0.08:
        continue
    families = []
    for d in rot.T:
        a = rng.uniform(-150, 150, (5, 3)) + [0, 0, 550]
        p = np.stack([a, a + 100 * d], axis=1)
        pix = f * p[:, :, :2] / p[:, :, 2:]
        families.append(pix)
    assert abs(focal(families, np.zeros(2))["f_px"] - f) < 1e-5
    try:
        val = focal(np.array(families) + rng.normal(0, 0.25, (3, 5, 2, 2)), np.zeros(2))
        errors.append(abs(val["f_px"] / f - 1))
    except ValueError:
        pass
print(
    "Focal trials accepted, median and p95 error",
    len(errors),
    np.percentile(errors, [50, 95]),
)


def sample():
    obs = []
    for reg, scale, pairs in [
        ("side", 12, [("bar", 40), ("diam", 24)]),
        ("front", 16, [("diam", 24), ("body", 41), ("cap", 30)]),
    ]:
        for k, l in pairs:
            obs.append(
                dict(
                    feature=k, region=reg, px=scale * l + rng.normal(0, 0.5), sd_px=0.5
                )
            )
    return network(
        dict(
            anchors={"bar": [40 + rng.normal(0, 0.05), 0.05]},
            readings=obs,
            sums={"total": {"body": 1, "cap": 1}},
        )
    )["sums"]["total"]


z = [sample() for _ in range(2000)]
e = np.array([abs(q["mm"] - 71) for q in z])
print(
    "Length MAE, p95, coverage",
    e.mean(),
    np.percentile(e, 95),
    np.mean(e < 1.96 * np.array([q["sd_mm"] for q in z])),
)
assert e.mean() < 0.3
with tempfile.TemporaryDirectory() as tmp:
    p = Path(tmp) / "marker.png"
    ar = cv.aruco
    im = np.pad(
        ar.generateImageMarker(ar.getPredefinedDictionary(ar.DICT_4X4_50), 3, 300),
        100,
        constant_values=255,
    )
    cv.imencode(".png", im)[1].tofile(str(p))
    r = probe(
        dict(
            views=[
                dict(
                    path=str(p),
                    corners=[[102, 101]],
                    marker=dict(
                        id=3, side_mm=30, coplanar=True, points=[[150, 200], [350, 200]]
                    ),
                )
            ]
        ),
        None,
    )["views"][0]
    assert (
        abs(np.diff(r["plane_mm"], axis=0)[0, 0] - 20) < 0.1
        and r["corners_px"][0][0] < 101
    )
    print("Marker and corner checks passed")
