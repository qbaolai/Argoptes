"""Project known scenes independently of the estimator."""

import sys
import tempfile
from pathlib import Path

import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import functools
import operator

import eyes11 as e


def scene(root, kind, flat=False):
    vs = []
    K = np.array([[900.0, 0, 599.5], [0, 900, 449.5], [0, 0, 1]])
    xyz = {
        "a": [-20, 0, -20],
        "b": [20, 0, -20],
        "c": [0, -20, -20],
        "d": [0, 20, -20],
        "e": [-20, 40, -20],
        "f": [20, 40, -20],
    }
    rules = [
        {"kind": k, "ids": list(ids), "sigma": s}
        for k, ids, s in [
            ("parallel", "abef", 0.01),
            ("perpendicular", "abcd", 0.01),
            ("symmetry", "cdef", 1),
            ("concentric", "abcd", 1),
        ]
    ]
    # Mirror a to e about y=20.
    rules[2]["ids"] = list("aedc")
    for i, angles in enumerate([[0.4, 0.3, 0], [-0.45, -0.3, 0.1], [0.55, -0.35, 0.2]]):
        path = str(root / f"{i}.png")
        cv.imwrite(path, np.full((900, 1200, 3), 230 + i, np.uint8))
        r = np.array(angles) * int(not flat)
        t = np.array([0.0, 0.0, 350 + i * 20])
        R = cv.Rodrigues(r)[0]

        def uv(p, r=r, t=t):
            return cv.projectPoints(np.array(p, float), r, t, K, None)[0][:, 0].tolist()

        stations = [
            functools.reduce(operator.iadd, uv([[x, -15, 0], [x, 15, 0]]), []) + [x]
            for x in range(-110, 111, 20)
        ]
        v = {"path": path, "width_mm": 30, "stations": stations}
        if kind:
            v["points"] = {k: uv([p])[0] for k, p in xyz.items()}
            theta = np.arange(16) * np.pi / 8
            circle = np.column_stack((np.cos(theta), np.sin(theta), np.zeros(16)))
            if kind == "barrel":
                ray = -R.T @ t - [0, 0, -20]
                ray[0] = 0
                normal = ray / np.linalg.norm(ray)
                perp = np.cross(normal, [1, 0, 0])
                obj = [
                    [x, 0, -20]
                    + normal * 400 / np.linalg.norm(ray)
                    + sign * perp * np.sqrt(400 - 400**2 / (ray @ ray))
                    for x in range(-40, 41, 10)
                    for sign in [-1, 1]
                ]
                dims = [20]
            elif kind == "box":
                obj = [
                    [x, y, z]
                    for z in [0, -30]
                    for x, y in [(0, 0), (40, 0), (40, 25), (0, 25)]
                ]
                dims = [40, 25, 30]
            elif kind == "cone":
                obj = np.vstack([[0, 0, -40], circle * 20])
                dims = [20, 40]
            else:
                center = np.array([0, 0, -20])
                ray = -R.T @ t - center
                normal = ray / np.linalg.norm(ray)
                u = np.cross(normal, [1, 0, 0])
                u /= np.linalg.norm(u)
                obj = (
                    center
                    + normal * 400 / np.linalg.norm(ray)
                    + np.sqrt(400 - 400**2 / (ray @ ray))
                    * (circle @ np.stack([u, np.cross(normal, u), normal]))
                )
                dims = [20]
            v["object"] = uv(obj)
        vs.append(v)
    o = {"views": vs, "shared_camera": True}
    if kind:
        o.update(
            shape={
                "kind": kind,
                "origin_mm": [1, 16],
                "dimensions_mm": [i * 0.9 for i in dims],
            },
            landmarks={k: (np.array(p) + [1, 15, 0]).tolist() for k, p in xyz.items()},
            constraints=rules,
        )
    result = e.run("selfcal", o)
    fit = result["estimate"]
    if flat:
        assert fit is None
    else:
        assert fit and abs(fit["focal_px"] - 900) < 0.01, result
        assert np.allclose(fit["dimensions_mm"], dims, atol=0.01)
        assert np.allclose(fit["landmarks"]["a"], [-20, 15, -20], atol=0.01)
        assert (
            abs(
                fit["poses"][0]["support_mm"]
                - 350 * cv.Rodrigues(np.array([0.4, 0.3, 0]))[0][2, 2]
            )
            < 0.01
        )

        if kind == "box":
            rng = np.random.default_rng(864)
            for v in vs:
                q = np.array(v["stations"])
                q[:, :4] += rng.normal(0, 0.35, q[:, :4].shape)
                v["stations"] = q.tolist()
                v["object"] = (
                    np.array(v["object"]) + rng.normal(0, 0.35, (8, 2))
                ).tolist()
            noisy = e.run("selfcal", dict(o, radial=True))
            print(
                "Noisy box",
                noisy["estimate"]["focal_px"],
                noisy["estimate"]["dimensions_mm"],
            )
            assert abs(noisy["estimate"]["focal_px"] - 900) < 45
            assert np.allclose(noisy["estimate"]["dimensions_mm"], dims, rtol=0.04)
            vs[0]["stations"][1][0] += 12
            assert e.run("selfcal", o)["estimate"] is None


def barrel(root):
    vs = []
    for i, H in enumerate([100, 180, 350]):
        s = 900 / H
        y = 900 * 14 / np.sqrt((H - 14) ** 2 - 14**2)
        vs.append(
            {
                "path": str(root / f"{i}.png"),
                "references": [
                    {"a": [50, j], "b": [50 + 100 * s, j], "mm": 100} for j in [50, 100]
                ],
                "ruler_height_mm": 0,
                "sides": [
                    [[x, 449.5 + d * y] for x in range(400, 800, 20)] for d in [-1, 1]
                ],
            }
        )
    opts = {"supported": True, "frontoparallel": True, "shared_lens_and_barrel": True}
    assert e.run("rangefit", dict(views=vs[:1], **opts))["estimate"] is None
    result = e.run("rangefit", dict(views=vs, **opts))
    assert abs(result["estimate"]["diameter_mm"] - 28) < 0.1, result


with tempfile.TemporaryDirectory() as tmp:
    e.ROOT = Path(tmp)
    for kind in ["box", "cone", "sphere", "barrel"]:
        scene(e.ROOT, kind)
    scene(e.ROOT, None, True)
    barrel(e.ROOT)
    print("P1 checks passed")
