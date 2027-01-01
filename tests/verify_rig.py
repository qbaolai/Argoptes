"""Unknown camera geometry on synthetic, identified landmarks. No private data."""

import copy
import hashlib
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from rigsolve import _solve, rig

ANCHORS = {
    f"A{j:02d}": p
    for j, p in enumerate(
        [
            [-71, -46, 0],
            [70, -42, 0],
            [73, 46, 0],
            [-71, 44, 0],
            [-65, 0, 0],
            [66, -6, 0],
            [3, -45, 0],
            [-2, 46, 0],
            [-61, -41, 32],
            [59, -36, 32],
            [59, 39, 32],
            [-61, 38, 32],
            [-56, 0, 32],
            [55, -3, 32],
            [8, -37, 32],
            [3, 41, 32],
        ]
    )
}
CHECKS = {
    "W0": [-42, -22, 8],
    "W1": [47, -13, 21],
    "W2": [-48, 31, 17],
    "W3": [31, 32, 22],
}
BARS = {"J": [-52, -29, 5], "K": [51, -29, 5], "L": [12, 21, 1], "M": [12, 21, 30]}
PART = {"P": [-28, -3, 14], "Q": [29, -3, 14], "R": [-24, 14, 2], "S": [-24, 14, 27]}
TRUE = np.array([57.0, 25.0])


def scene(seed=0, noise=0.0, mode="clean", angle=44, third=False):
    # This independent forward model uses OpenCV, off-center principal
    # points, different cameras, and a physical change of viewpoint.
    rng = np.random.default_rng(seed)
    ids = ANCHORS | CHECKS | BARS | PART
    X = np.array(list(ids.values()), float)
    if mode == "shared_print":
        X[:20, :2] *= 0.99
    elif mode in ("shrink_y", "checked_y"):
        X[-4:-2] = [[2, -28, 14], [2, 29, 14]]
        if mode == "shrink_y":
            X[:20, 1] *= 0.99
        else:
            X[20:22] = [[-52, -35, 5], [-52, 35, 5]]
    elif mode == "tier":
        X[8:16, 2] += 1.3
    elif mode == "outside":
        X[-1, 2] = 55
    elif mode == "parallel":
        X[23] = X[22] + [29.0, 0, 0]
    elif mode == "no_depth":
        X[22] = [30, 0, 6]
        X[23] = X[22] + [0.0, 29, 0]
    views = []
    for j, yaw in enumerate([-angle / 2, angle / 2] + ([0] if third else [])):
        f = rng.uniform(1600, 1990)
        K = np.array(
            [
                [f, 0, 780 + rng.uniform(-12, 12)],
                [0, f, 595 + rng.uniform(-11, 11)],
                [0, 0, 1.0],
            ]
        )
        tilts = cv.Rodrigues(
            np.array(
                [
                    np.deg2rad(30)
                    if j == 2 and third == "oblique"
                    else rng.uniform(-0.035, 0.035),
                    np.deg2rad(yaw),
                    0.03,
                ]
            )
        )[0]
        rot = tilts @ np.diag([1.0, -1.0, -1.0])
        t = np.array([0.0, 0.0, rng.uniform(260, 330)]) - rot @ np.array(
            [0.0, 0.0, 16.0]
        )
        d = np.array([-0.25, 0, 0, 0, 0]) if mode == "distortion" else None
        y = cv.projectPoints(X, cv.Rodrigues(rot)[0], t, K, d)[0][:, 0]
        y += rng.normal(0, noise, y.shape)
        assert np.min(y) > 0 and (y < [1600, 1200]).all()
        views.append({"state": "rig-A", "points": dict(zip(ids, y.tolist()))})
    return {
        "views": views,
        "anchors": copy.deepcopy(ANCHORS),
        "checks": copy.deepcopy(CHECKS),
        "bars": [
            {"ids": ["J", "K"], "mm": 70 if mode == "checked_y" else 103},
            {"ids": ["L", "M"], "mm": 29},
        ],
        "lengths": [["P", "Q"], ["R", "S"]],
        "sd_px": max(noise, 0.1),
        "undistorted": True,
    }


def render(o, directory):
    directory = Path(directory)
    directory.mkdir(exist_ok=True, parents=True)
    for i, v in enumerate(o["views"], 1):
        path = directory / f"pose{i}.png"
        im = np.full((1200, 1600, 3), 42, "uint8")
        for p in v["points"].values():
            x = tuple(np.rint(p).astype(int))
            cv.circle(im, x, 5, (236, 230, 224), -1, cv.LINE_AA)
        cv.putText(
            im,
            "Synthetic points / pose " + str(i),
            (20, 1150),
            0,
            1,
            (240, 240, 240),
            2,
        )
        cv.imencode(".png", im)[1].tofile(str(path))
        v["path"] = str(path.resolve())
    (directory / "options.json").write_text(json.dumps(o, indent=2), encoding="utf8")
    return o


def baseline(o):
    """Reproduce the lab's fixed-gauge linear camera and triangulation, no gates."""
    X = np.array(list(o["anchors"].values()), float)
    xyz = np.c_[X / 70, np.ones(len(X))]
    projections = []
    for v in o["views"]:
        q = np.array([v["points"][k] for k in o["anchors"]])
        u = (q - [800, 600]) / 650
        z = np.zeros_like(xyz)
        m = np.vstack(
            [
                np.c_[xyz, z, -u[:, 0:1] * xyz[:, :3]],
                np.c_[z, xyz, -u[:, 1:2] * xyz[:, :3]],
            ]
        )
        P = np.r_[np.linalg.lstsq(m, u.T.ravel(), rcond=None)[0], 1].reshape(3, 4)
        projections.append(P)
    recovered = {}
    for key in PART:
        a = []
        for v, p in zip(o["views"], projections):
            a.extend(
                p[:2]
                - ((np.array(v["points"][key]) - [800, 600]) / 650)[:, None] * p[2]
            )
        m = np.asarray(a)
        recovered[key] = 70 * np.linalg.lstsq(m[:, :3], -m[:, 3], rcond=None)[0]
    return np.array(
        [np.linalg.norm(recovered[a] - recovered[b]) for a, b in o["lengths"]]
    )


def rejects(o):
    try:
        _solve(o)
    except ValueError:
        return
    raise AssertionError("Invalid geometry accepted")


def review(o, message):
    result = _solve(o)
    assert result["status"] == "review" and any(
        message in issue for issue in result["issues"]
    ), result["issues"]
    assert result["xyz_mm"] == {} and result["dimensions"]["lengths"] == []


def experiment(n=24):
    for mode, noise, angle in [
        ("clean", 0.25, 44),
        ("clean", 0.25, 4),
        ("shared_print", 0.25, 44),
        ("distortion", 0.25, 44),
        ("tier", 0.25, 44),
        ("clean", 1.0, 44),
    ]:
        old = []
        new = []
        paired = []
        for seed in range(n):
            o = scene(228 + seed, noise, mode, angle)
            old.append(abs(baseline(o) - TRUE))
            r = _solve(o)
            if r["status"] == "checks_passed":
                ds = r["dimensions"]["lengths"]
                paired.append(old[-1])
                new.append(abs(np.array([b["mm"] for b in ds]) - TRUE))
        before = (np.max(old, axis=1) > 0.5).sum()
        after = sum(max(row) > 0.5 for row in new)
        print(
            mode,
            noise,
            angle,
            "kept",
            len(new),
            "of",
            n,
            "errors >0.5 mm before, after",
            before,
            after,
            "accepted P95 XY,Z linear and refined",
            *[np.round(np.quantile(a, 0.95, axis=0), 4) for a in [paired, new] if a],
        )
        if mode == "clean" and noise == 0.25 and angle == 44:
            assert len(new) >= 0.9 * n and after == 0
        if mode == "shared_print":
            assert before > 0.75 * n and not new
        if mode in ("tier", "distortion") or angle == 4 or noise == 1.0:
            assert not new


def test_next_view(n=64):
    # Pair and both choices of third view share the first two images.
    metrics = []
    for third in (False, True, "oblique"):
        errors = []
        for seed in range(700, 700 + n):
            r = _solve(scene(seed, 0.25, third=third))
            if r["status"] == "checks_passed":
                if not third:
                    directions = np.array(r["next_view"]["directions_to_camera"])
                    assert np.allclose(np.linalg.norm(directions, axis=1), 1)
                    assert np.isclose(directions[0] @ directions[1], 0.5)
                errors.append(
                    abs(np.array([d["mm"] for d in r["dimensions"]["lengths"]]) - TRUE)
                )
        assert len(errors) >= 0.95 * n
        metrics.append(np.quantile(errors, 0.95, axis=0))
        print(
            "third view",
            third,
            "retained",
            len(errors),
            "of",
            n,
            "P95 XY,Z",
            np.round(metrics[-1], 4),
        )
    assert metrics[2][1] < 0.9 * min(metrics[0][1], metrics[1][1])


if __name__ == "__main__":
    clean = scene()
    r = _solve(clean)
    assert r["status"] == "checks_passed", r["issues"]
    assert (
        np.max(
            abs(np.array(list(r["xyz_mm"].values())) - np.array(list(PART.values())))
        )
        < 1e-6
    )
    assert all(x["conditional_sd_mm"] > 0 for x in r["dimensions"]["lengths"])
    two = _solve(scene(noise=0.15))
    three = scene(noise=0.15, third=True)
    del three["views"][2]["points"]["P"]
    three = _solve(three)
    assert three["status"] == "checks_passed" and two["status"] == "checks_passed"
    assert three["dimensions"]["lengths"][0]["layers"] == ["map1", "map2"]
    assert len(three["tracks"]["P"]["views"]) == 2
    assert (
        three["dimensions"]["lengths"][0]["conditional_sd_mm"]
        < two["dimensions"]["lengths"][0]["conditional_sd_mm"]
    )
    for key, val in [
        ("undistorted", False),
        ("bars", []),
        ("sd_px", float("nan")),
        ("lengths", [["J", "Q"]]),
        ("lengths", [["P", "P"]]),
    ]:
        rejects({**clean, key: val})
    for z in (0, 1):
        o = scene()
        for p in o["anchors"].values():
            p[2] = min(z, p[2])
        rejects(o)
    o = scene()
    for i, p in enumerate(o["anchors"].values()):
        p[:] = [7 * i, 0.001 * (i % 3), 0.001 * (i % 4)]
    rejects(o)
    o = scene()
    for k in list(ANCHORS)[9:]:
        del o["views"][0]["points"][k]
    rejects(o)
    o = scene()
    for i, p in enumerate(o["checks"].values()):
        p[:] = [10 * i, 7, 3]
    rejects(o)
    o = scene()
    o["views"][0]["state"] = "moved"
    rejects(o)
    o = scene()
    o["views"][0]["points"]["P"] = o["views"][0]["points"]["Q"]
    rejects(o)
    o = scene()
    o["views"][0]["points"]["W1"][1] += 4
    review(o, "held-out")
    o = scene()
    o["views"][0]["points"]["A02"][1] += 12
    review(o, "anchor error")
    o = scene()
    o["views"][0]["points"]["Q"][1] += 9
    review(o, "Track Q")
    review(scene(angle=0), "Weak ray")
    review(scene(mode="outside"), "outside")
    # A fixture compressed along Y passes checks on X and Z while an unknown
    # Y dimension is wrong. A parallel witness is needed to test that scale.
    y_scene = scene(mode="shrink_y")
    assert abs(baseline(y_scene)[0] - TRUE[0]) > 0.5
    review(y_scene, "direction")
    assert _solve(scene(mode="checked_y"))["status"] == "checks_passed"
    review(scene(mode="parallel"), "parallel")
    review(scene(mode="no_depth"), "depth")
    with TemporaryDirectory() as name:
        folder = Path(name)
        for mode in ["clean", "shared_print"]:
            base = folder / mode
            out = base / "evidence"
            out.mkdir(parents=True)
            o = render(scene(mode=mode), base)
            result = rig(o, out)
            assert set(result["output_sha256"]) == {"map1.png", "map2.png", "rig.csv"}
            for f, expected in result["output_sha256"].items():
                assert hashlib.sha256((out / f).read_bytes()).hexdigest() == expected
            assert (result["status"] == "checks_passed") == (mode == "clean")
            assert (",,,review" in (out / "rig.csv").read_text()) == (mode != "clean")
            json.dumps(result, allow_nan=False)
        o["views"][1]["path"] = o["views"][0]["path"]
        try:
            rig(o, folder)
        except ValueError as exc:
            assert "Duplicate image" in str(exc)
        else:
            raise AssertionError("duplicate accepted")
    experiment()
    test_next_view()
    print("Rig tests passed")
