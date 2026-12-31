import sys, tempfile, os
from pathlib import Path
import numpy as np
import cv2 as cv

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import eyes11 as e
from eyes10 import save


def reject(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("Should reject")


with tempfile.TemporaryDirectory() as td:
    t = Path(td)
    e.ROOT = t
    rng = np.random.default_rng(17)
    opt = dict(
        reference=dict(a=[10, 10], b=[210, 10], mm=100),
        features=[
            dict(id="Width", a=[80, 100], b=[220, 100], span_px=60),
            dict(id="Bore", kind="circle", a=[103, 250], b=[197, 250]),
            dict(id="Oval", kind="ellipse", a=[93, 370], b=[207, 370], minor_px=64),
        ],
    )
    errors = []
    raw = []
    for i in range(24):
        a, b = 80 + rng.uniform(-2, 2), 220 + rng.uniform(-2, 2)
        im = np.zeros((440 * 4, 320 * 4), np.uint8)
        im[240:560, round(4 * a) : round(4 * b)] = 200
        cv.circle(im, (600, 1000), 184, 200, -1)
        cv.ellipse(im, (600, 1480), (224, 128), 0, 0, 360, 200, -1)
        im = cv.resize(im, (320, 440), interpolation=cv.INTER_AREA)
        im[82:86, 74:89] = 0
        im = (im + rng.normal(0, 2 + i * 0.5, im.shape)).clip(0, 255).astype("uint8")
        opt["views"] = [dict(path=save(t, "image%d.png" % i, im))]
        r = e.run("fit2d", opt)
        w, c, q = r["rows"]
        errors.append(abs(w["estimate_mm"] - (b - a) / 2))
        raw.append(abs(140 - b + a) / 2)
        assert abs(c["estimate_mm"] - 46) < 0.35 and abs(q["estimate_mm"] - 56) < 0.45
        assert w["used"] < 82 and w["conditional_sd_mm"] > 0
    print(
        "Seed MAE, fit MAE, p95, max (mm)",
        np.mean(raw),
        np.mean(errors),
        np.percentile(errors, 95),
        max(errors),
    )
    assert np.mean(errors) < 0.1 and max(errors) < 0.25
    reject(
        lambda: e.run(
            "fit2d", dict(opt, views=[dict(path=save(t, "blank.png", im * 0))])
        )
    )
    reject(
        lambda: e.run(
            "fit2d",
            dict(opt, features=[dict(id="Z", a=[80, 100], b=[220, 100], height_mm=2)]),
        )
    )
    import json

    K = np.array([[800.0, 0, 320], [0, 800, 240], [0, 0, 1]])
    lens = t / "lens.json"
    lens.write_text(json.dumps(dict(K=K.tolist(), size=[640, 480], distortion=[0] * 5)))

    def board(x, y):
        return [320 + 1.6 * x, 240 + 1.6 * y, x, y]

    im = np.zeros((480, 640), np.uint8)
    im[:, 220:420] = 200
    plan = dict(
        views=[dict(path=save(t, "lift.png", im), camera=str(lens))],
        anchors=[board(x, y) for x in (-140, 0, 140) for y in (-100, 100)],
        checks=[board(-125, 5), board(125, -5)],
        features=[dict(id="width", a=[219, 230], b=[419, 230], height_mm=100)],
    )

    def width():
        return e.run("fit2d", plan)["rows"][0]["estimate_mm"]

    assert abs(width() - 100) < 0.01
    plan["features"][0]["height_mm"] = 0
    assert abs(width() - 125) < 0.01
    plan["features"][0]["height_mm"] = 550
    reject(width)
    plan["features"][0]["height_mm"] = 100
    plan["checks"][0][1] += 5
    reject(width)
    print("Height and independent point checks passed")

    from fit2d import metric

    d = np.array([-0.21, 0.06, 0.001, -0.002, 0.0])
    for tilt in (0.06, 0.23, 0.42, 0.59):
        r = np.array([tilt, -tilt / 3, 0.08])
        T = np.array([0.0, 0.0, 530.0])

        def project(p, z):
            return cv.projectPoints(np.c_[p, np.full(len(p), -z)], r, T, K, d)[0][:, 0]

        def observations(p):
            return np.c_[project(p, 0), p].tolist()

        anchors = observations(
            np.array([[x, y] for x in (-115.0, 0.0, 115.0) for y in (-90.0, 90.0)])
        )
        checks = observations(np.array([[32.0, 30.0], [-40.0, -20.0]]))
        convert, cal = metric(dict(anchors=anchors, checks=checks), K, d)
        for z in (0, 15, 50):
            pair = np.array([[-60.0, 20.0], [30.0, -20.0]])
            assert np.max(abs(convert(project(pair, z), z) - pair)) < 0.001
        reject(lambda: metric(dict(anchors=anchors, checks=anchors[:2]), K, d))
    print("12 tilted, distorted height projections passed")
