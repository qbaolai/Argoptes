"""Reprojection and recovery checks. No CAD or user files."""

import tempfile, sys, os
from pathlib import Path
import numpy as np
import cv2 as cv

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
temp = tempfile.TemporaryDirectory()
os.environ["ARGOPTES_DATA"] = temp.name
from eyes11 import run
from solids import FIELDS, vertices


def sample(kind, noise=0, auto=False, count=4, regular=False):
    d = dict(
        width=100,
        depth=65,
        height=80,
        cx=35,
        apex_x=43,
        apex_y=31,
        top_width=70,
        top_depth=50,
        offset_x=12,
        offset_y=8,
    )
    if regular:
        d.update(cx=50, depth=50 * np.sqrt(3), apex_x=50, apex_y=50 * np.sqrt(3) / 3)
    ids, p = vertices(kind, d)
    rng = np.random.default_rng(120)
    views = []
    for i, r in enumerate(
        [[2.4, 0.15, 0.3], [-2.2, 0.25, 0.7], [2.55, -0.4, -0.9], [-2.65, -0.3, -0.4]][
            :count
        ]
    ):
        K = np.array([[1150.0, 0, 640], [0, 1150, 480], [0, 0, 1]])
        rot = cv.Rodrigues(np.array(r))[0]
        t = np.array([0, 0, 510]) - rot @ p.mean(axis=0)
        q = cv.projectPoints(p, np.array(r), t, K, None)[0][:, 0, :]
        im = np.zeros((960, 1280, 3), np.uint8)
        for x in q:
            cv.circle(im, tuple(x.astype(int)), 3, (255, 255, 255), -1)
        path = Path(temp.name) / f"pose{i}.png"
        cv.imencode(".png", im)[1].tofile(str(path))
        pts = dict(zip(ids, (q + rng.normal(0, noise, q.shape)).tolist()))
        checks = {}
        if len(ids) >= 6:
            checks[ids[-1]] = pts.pop(ids[-1])
        v = dict(path=str(path), points=pts, checks=checks)
        if not auto:
            v["f_px"] = 1150
        views.append(v)
    return dict(kind=kind, width_mm=100, views=views), d


def reject(o):
    try:
        run("solid", o)
    except ValueError:
        return
    raise AssertionError("Expected rejection")


if __name__ == "__main__":
    for k in FIELDS:
        for noise in [0, 0.3]:
            o, d = sample(k, noise)
            r = run("solid", o)
            err = max(abs(v - d[n]) for n, v in r["dimensions"].items())
            print(k, noise, round(err, 5))
            assert err < (2 if noise else 0.001)
    o, d = sample("box", auto=True, count=2)
    del o["width_mm"]
    r = run("solid", o)
    assert r["units"] == "AB" and abs(r["dimensions"]["depth"] - 0.65) < 1e-4
    reject(dict(o, views=o["views"] * 2))
    reject(sample("tri_pyramid", count=2)[0])
    o, d = sample("tri_pyramid", count=2, regular=True)
    o.update(fixed_ratios={"cx": 0.5, "depth": np.sqrt(3) / 2}, centered_apex=True)
    r = run("solid", o)
    assert abs(r["dimensions"]["height"] - 80) < 0.001 and r["free_parameters"] == [
        "height"
    ]
    from solids import intersection

    assert intersection([[[0, 10], [20, 10]], [[5, 0], [5, 20]]], 40, 40)["pixel"] == [
        5,
        10,
    ]
    try:
        intersection([[[0, 10], [20, 10]], [[0, 11], [20, 11]]], 40, 40)
    except ValueError:
        pass
    else:
        raise AssertionError("Parallel edges accepted")
    print("Solid tests passed")
