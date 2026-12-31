"""Generate contact points geometrically, project distorted images and recover metric dimensions."""

import sys, json, tempfile
from pathlib import Path
import numpy as np
import cv2 as cv

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import eyes11
from cylinder import solve


def reject(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("Expected refusal")


rng = np.random.default_rng(345)
K = np.array([[1130.0, 0, 622], [0, 1100, 471], [0, 0, 1]])
d = np.array([-0.11, 0.02, 0.001, -0.001, 0])
err = []
raw = []
noisy = []
with tempfile.TemporaryDirectory() as folder:
    t = Path(folder)
    eyes11.ROOT = t
    im = t / "scene.png"
    cv.imwrite(str(im), np.zeros((960, 1280, 3), np.uint8))
    lens = t / "camera.json"
    lens.write_text(
        json.dumps(dict(K=K.tolist(), size=[1280, 960], distortion=d.tolist()))
    )
    for i in range(48):
        H = rng.uniform(270, 540)
        r = rng.uniform(6, 24)
        rot = rng.uniform(-0.33, 0.33, 3)
        R = cv.Rodrigues(rot)[0]
        T = np.array([0.0, 0.0, H])
        C = -R.T @ T
        center = np.array([rng.uniform(-28, 28), rng.uniform(-18, 18), -r])

        def project(p, dist=d):
            return cv.projectPoints(np.array(p, float), rot, T, K, dist)[0][:, 0]

        def rows(xy):
            return np.c_[project(np.c_[xy, np.zeros(len(xy))]), xy].tolist()

        # Exact tangencies from right triangles in the cross section.
        w = C[1:] - center[1:]
        beta = np.arccos(r / np.linalg.norm(w))
        sides = []
        for sign in (-1, 1):
            angle = np.arctan2(w[1], w[0]) + sign * beta
            contact = center[1:] + r * np.array([np.cos(angle), np.sin(angle)])
            sides.append(project([[x, *contact] for x in np.linspace(-27, 27, 14)]))
        ends = []
        for sign, rho in [(-1, r), (1, 0.6 * r)]:
            theta = np.arange(10000) * np.pi / 5000
            ring = np.array(
                [
                    np.full(len(theta), sign * 40.0),
                    center[1] + rho * np.cos(theta),
                    center[2] + rho * np.sin(theta),
                ]
            ).T
            # Image extrema from dense sampling, no inverse formula.
            x = project(ring, None)[:, 0]
            u = x.max() if sign > 0 else x.min()
            normalised = np.array(
                [[(u - K[0, 2]) / K[0, 0], v, 1.0] for v in [-0.1, 0.1]]
            )
            line = cv.projectPoints(normalised, np.zeros(3), np.zeros(3), K, d)[0][:, 0]
            ends.append(dict(line=line.tolist(), radius_mm=rho))
        a = solve(sides, K, d, R, C, ends)
        err.append([abs(a["diameter_mm"] - 2 * r), abs(a["length_mm"] - 80)])

        def plane(p):
            direction = np.c_[cv.undistortPoints(p, K, d)[:, 0], np.ones(len(p))] @ R
            return C - direction * C[2] / direction[:, 2, None]

        jitter = [p + rng.normal(0, 0.35, p.shape) for p in sides]
        raw.append(
            abs(abs(np.mean(plane(jitter[0])[:, 1] - plane(jitter[1])[:, 1])) - 2 * r)
        )
        noisy.append(abs(solve(jitter, K, d, R, C)["diameter_mm"] - 2 * r))
        if i == 0:
            plan = dict(
                views=[dict(path=str(im), camera=str(lens))],
                supported=True,
                anchors=rows([[x, y] for x in (-75, 0, 75) for y in (-55, 55)]),
                checks=rows([[-30, 18], [31, -15]]),
                sides=[p.tolist() for p in sides],
                ends=ends,
            )
            bad = [p.copy() for p in sides]
            bad[1][[1, 6, 9], 1] += 25
            filtered = solve(bad, K, d, R, C)
            assert filtered["issues"] and abs(filtered["diameter_mm"] - 2 * r) < 0.001
            bad[1][[0, 5, 8, 13], 1] += 25
            reject(lambda: solve(bad, K, d, R, C))
            result = eyes11.run("cylinder", plan)
            assert abs(result["rows"][0]["diameter_mm"] - 2 * r) < 0.002
            reject(lambda: eyes11.run("cylinder", dict(plan, supported=False)))
            reject(
                lambda: eyes11.run("cylinder", dict(plan, checks=plan["anchors"][:2]))
            )
            reject(
                lambda: eyes11.run("cylinder", dict(plan, sides=[plan["sides"][0]] * 2))
            )
            reject(lambda: eyes11.run("cylinder", dict(plan, ends=[ends[0]] * 2)))
    print("Max clean diameter and length errors", np.max(err, axis=0))
    print(
        "Diameter MAE support projection",
        np.mean(raw),
        "0.35 px jitter corrected MAE, P95, max",
        np.mean(noisy),
        np.percentile(noisy, 95),
        max(noisy),
    )
    assert np.max(err) < 0.001 and np.mean(noisy) < 0.12

    # Centred analytic cross-check, same observed ruler scale but different distances.
    ref = [dict(a=[100, y], b=[300, y], mm=50) for y in [60, 120]]
    opt = dict(
        views=[dict(path=str(im))],
        supported=True,
        sensitivity=dict(
            references=ref, camera_heights_mm=[180, 360], ruler_height_mm=0
        ),
        sides=[[[x, y] for x in [420, 520, 620, 720, 820]] for y in [429.5, 529.5]],
    )
    result = eyes11.run("cylinder", opt)
    assert result["mode"] == "sensitivity" and result["status"] == "review"
    for h, row in zip([180, 360], result["rows"]):
        t = 12.5 / h
        assert abs(row["diameter_mm"] - 25 / (np.sqrt(1 + t * t) + t)) < 1e-6
    reject(lambda: eyes11.run("cylinder", dict(opt, views=plan["views"])))
    print("Analytic ambiguity and outlier checks passed")
