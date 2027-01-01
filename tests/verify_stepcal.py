"""Independent forward projection of a circular cylinder and two scale levels."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import eyes11 as eyes
from stepcal import stepcal


def scene(base, seed=0, noise=0.25, step=24, mode="ideal"):
    rng = np.random.default_rng(seed)
    h, w = 1300, 1800
    H = rng.uniform(190, 340)
    f = rng.uniform(1400, 1950)
    D = rng.uniform(16, 35)
    cx = rng.uniform(-22, 22)
    r = D / 2
    z0 = rng.uniform(0, 3)
    roll = rng.uniform(-0.20, 0.20)
    axis = np.array([np.cos(roll), np.sin(roll)])
    n = np.array([-axis[1], axis[0]])
    pp = np.array([(w - 1) / 2, (h - 1) / 2])
    im = np.full((h, w, 3), 224, np.uint8)

    def project(x, y, z):
        return pp + f / (H - z) * (x * axis + y * n)

    def measure(p):
        return (p + rng.normal(0, noise, p.shape)).tolist()

    def bar(a, b, z, check=False):
        delta = 0.9 if mode == "offset" and not check and z > z0 else 0
        line = np.array([project(*p, z + delta) for p in (a, b)])
        assert (line >= 0).all() and (line < [w, h]).all()
        cv.line(im, *np.rint(line).astype(int), (105, 105, 105), 4, cv.LINE_AA)
        p, q = measure(line)
        mm = np.linalg.norm(np.subtract(a, b))
        if mode == "shrink" and not check:
            mm *= 1.02
        return {"a": p, "b": q, "mm": float(mm)}

    levels = []
    for i, sign in enumerate([-1, 1]):
        z = z0 + i * step
        refs = [
            bar((-51, 44 * sign), (51, 44 * sign), z),
            bar((61 * sign, -34), (61 * sign, 34), z),
        ]
        levels.append({"z_mm": z, "references": refs})
    z = z0 + step / 2
    checks = [dict(bar((-45, -51), (45, -51), z, True), z_mm=z)]
    if mode == "mismatch":
        checks[0]["mm"] += 1.8
    # Independently sample the visible extrema of the projected cross section.
    a = np.linspace(0, 2 * np.pi, 10001)
    projected = f * (cx + r * np.sin(a)) / (H - r - r * np.cos(a))
    side = []
    for dist in [projected.min(), projected.max()]:
        pts = np.array([pp + x * axis + dist * n for x in np.linspace(-155, 155, 9)])
        side.append(measure(pts))
    if mode == "taper":
        side[0][0][1] += 20
    cv.fillConvexPoly(
        im,
        np.rint([side[0][0], side[0][-1], side[1][-1], side[1][0]]).astype("i"),
        (85, 110, 82),
        cv.LINE_AA,
    )
    path = base / "source.png"
    assert cv.imwrite(str(path), im)
    return (
        {
            "views": [{"path": str(path)}],
            "frontoparallel": True,
            "supported": True,
            "circular": True,
            "undistorted": True,
            "square_pixels": True,
            "sd_px": max(0.1, noise),
            "step_sd_mm": 0.1,
            "levels": levels,
            "checks": checks,
            "sides": side,
        },
        D,
        H,
        f,
    )


def run(base):
    eyes.ROOT = base / "reports"
    o, d, h, f = scene(base, noise=0)
    r = eyes.run("stepcal", o)
    assert abs(r["estimate"]["diameter_mm"] - d) < 1e-4
    assert np.allclose([r["estimate"]["support_mm"], r["estimate"]["focal_px"]], [h, f])
    assert (
        eyes.run("brief", {"receipt": r["receipt"]})["scope"] == "conditional_cylinder"
    )
    for mode, step in [
        ("ideal", 0.12),
        ("shrink", 24),
        ("mismatch", 24),
        ("taper", 24),
    ]:
        o, *_ = scene(base, step=step, mode=mode)
        r = eyes.run("stepcal", o)
        assert not r["agent"]["conditional_observations"] and r["estimate"] is None, (
            mode,
            r,
        )
    o, *_ = scene(base, seed=2, noise=0, mode="shrink")
    q = o["checks"][0]
    q["b"] = (np.array(q["a"]) + (np.array(q["b"]) - q["a"]) / 9).tolist()
    q["mm"] /= 9
    assert eyes.run("stepcal", o)["reason"] == "SHORT_HEIGHT_CHECK"
    o["frontoparallel"] = False
    try:
        eyes.run("stepcal", o)
    except ValueError:
        pass
    else:
        raise AssertionError("Unconfirmed geometry accepted")
    for seed in range(12):
        o, *_ = scene(base, seed=seed, noise=0, step=6)
        for ref in o["levels"][1]["references"]:
            ref["mm"] *= 0.990
        r = eyes.run("stepcal", o)
        assert r["estimate"] is None and "OUTSIDE_HEIGHT_RANGE" in r["issues"], r
    print("All 12 low-step extrapolation cases blocked")
    for mode in ("ideal", "offset"):
        errors = []
        for i in range(60):
            o, true, _, _ = scene(base, seed=i, mode=mode)
            folder = base / f"{mode}{i}"
            folder.mkdir()
            r = stepcal(o, folder)
            if (a := r["estimate"]) is not None:
                errors.append(
                    [
                        abs(a["uncorrected_width_mm"] - true),
                        abs(a["diameter_mm"] - true),
                        r["conditional_p95_shift_mm"],
                    ]
                )
        if mode == "ideal":
            assert len(errors) >= 54
        if errors:
            avg = np.mean(errors, axis=0)
            p95 = np.quantile(errors, 0.95, axis=0)
            print(
                mode,
                "kept",
                len(errors),
                "of 60. MAE naive vs corrected, mean predicted shift",
                avg,
                "P95",
                p95,
            )
            assert avg[1] < avg[0] and p95[1] < 0.25


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run(Path(tmp))
