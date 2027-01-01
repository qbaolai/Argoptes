"""RC13. Render analytic rims with independent 3D projection and supersampling."""

import csv
import hashlib
import json
import sys
import tempfile
from pathlib import Path

import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from eyes10 import save
from hole_pattern import holes

TARGETS = np.array(
    [[-46, -26, 12], [41, -21, 16], [-41, 28, 9], [45, 27, 11], [0, -8, 25]], float
)
ANCHORS = np.array([[x, y] for x in (-70, 0, 70) for y in (-49, 49)], float)
CHECKS = np.array([[-63, 0], [62, 14], [12, 42]], float)


def scene(base, index, noise=0.0, negative=False, *, mode="standard", seed=1700):
    rng = np.random.default_rng(seed + index)
    factor = 4
    w, h = 1040, 840
    z = rng.uniform(190, 345)
    f = z * rng.uniform(3.75, 4.6)
    K = np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]])
    distortion = (
        np.array([-0.22, 0.03, 0.001, -0.002, 0]) if index % 3 == 2 else np.zeros(5)
    )
    r = np.array(
        [np.deg2rad(-48 + index * 5), rng.uniform(-0.4, 0.4), rng.uniform(-0.24, 0.24)]
    )
    t = np.r_[rng.uniform(-5, 5, 2), z]

    def project(x):
        return cv.projectPoints(np.c_[x, np.zeros(len(x))], r, t, K, distortion)[0][
            :, 0
        ]

    def samples(x):
        return np.c_[project(x) + rng.normal(0, noise, x.shape), x].tolist()

    theta = np.linspace(0, 2 * np.pi, 512, endpoint=False)
    unit = np.c_[np.cos(theta), np.sin(theta)]
    im = np.full((h * factor, w * factor), 206, np.uint8)

    def polygon(x, color):
        vertices = np.rint((project(x) + 0.5) * factor - 0.5).astype(np.int32)
        cv.fillPoly(im, [vertices], color)

    def disk(x, y, d, color=22):
        # Ray-plane intersection at subpixel centers avoids the half-pixel
        # dilation of filled polygons, even at high tilt and with lens warp.
        bound = (project(unit * np.asarray(d) / 2 + [x, y]) + 0.5) * factor
        x0, y0 = np.maximum(0, np.floor(bound.min(0)).astype(int) - 1)
        x1, y1 = np.minimum(
            [w * factor, h * factor], np.ceil(bound.max(0)).astype(int) + 1
        )
        u, v = np.meshgrid(np.arange(x0, x1), np.arange(y0, y1))
        uv = (np.c_[u.ravel(), v.ravel()] + 0.5) / factor - 0.5
        rays = cv.undistortPoints(uv[:, None], K, distortion)[:, 0]
        rot = cv.Rodrigues(r)[0]
        c = -rot.T @ t
        world_dirs = np.c_[rays, np.ones(len(rays))] @ rot
        xy = c[:2] - world_dirs[:, :2] * c[2] / world_dirs[:, 2, None]
        inside = ((2 * (xy - [x, y]) / np.asarray(d)) ** 2).sum(axis=1) <= 1
        im[v.ravel()[inside], u.ravel()[inside]] = color

    if not negative:
        for x, y, d in TARGETS:
            disk(x, y, d)
    # Noncircular, square, annular, partly outside hull and partly occluded.
    disk(-22, 13, [12, 10.4])
    polygon(np.array([[18, 6], [28, 6], [28, 16], [18, 16]], float), 22)
    disk(0, 24, 15)
    disk(0, 24, 11, 206)
    disk(-68, 20, 14)
    disk(-22, -30, 12)
    polygon(np.array([[-27, -41], [-15, -41], [-15, -30], [-27, -30]], float), 206)
    im = cv.resize(im, (w, h), interpolation=cv.INTER_AREA)
    sigma = rng.uniform(0.55, 1.65)
    im = cv.GaussianBlur(
        im, (0, 0), sigma, sigmaY=2.8 if mode == "anisotropic" else sigma
    )
    if mode in ("bright", "dark"):
        im = np.rint(
            255 * (im.astype(float) / 255) ** (0.55 if mode == "bright" else 1.9)
        )
    im = np.clip(
        im.astype(float) + np.linspace(-24, 24, w) + rng.normal(0, 3.2, im.shape),
        0,
        255,
    ).astype(np.uint8)
    if index % 2:
        im = 255 - im
    if mode == "jpeg":
        im = cv.imdecode(cv.imencode(".jpg", im, [cv.IMWRITE_JPEG_QUALITY, 32])[1], 0)
    view = {"path": save(base, "source.png", im)}
    if distortion.any():
        camera = base / "camera.json"
        camera.write_text(
            json.dumps(
                {"K": K.tolist(), "size": [w, h], "distortion": distortion.tolist()}
            )
        )
        view["camera"] = str(camera)
    return {
        "views": [view],
        "anchors": samples(ANCHORS),
        "checks": samples(CHECKS),
        "polarity": "light" if index % 2 else "dark",
        "diameter_mm": [7, 30],
        "max_check_mm": 0.38,
        "coplanar": True,
    }


def run(base):
    errors = []
    noisy = []
    missed = 0
    for i in range(20):
        case = base / f"scene-{i}"
        case.mkdir()
        out = case / "report"
        out.mkdir()
        options = scene(case, i, noise=0.12 if i >= 10 else 0)
        result = holes(options, out)
        assert result["status"] == "review"
        assert result["scope"] == "checked_plane_only"
        assert result["max_check_mm"] <= options["max_check_mm"]
        assert np.array(result["mm_to_px"]).shape == (3, 3)
        assert set(result["output_sha256"]) == {"edges.csv", "holes.csv", "map1.png"}
        for name, digest in result["output_sha256"].items():
            assert digest == hashlib.sha256((out / name).read_bytes()).hexdigest()
        with (out / "edges.csv").open() as stream:
            assert len(list(csv.DictReader(stream))) == 128 * len(result["features"])
        matched = set()
        for f in result["features"]:
            distances = np.linalg.norm(TARGETS[:, :2] - f["center_mm"], axis=1)
            k = distances.argmin()
            assert distances[k] < 0.3 and k not in matched, (i, f)
            matched.add(k)
            true = TARGETS[k]
            row = [
                np.linalg.norm(f["seed_center_mm"] - true[:2]),
                distances[k],
                abs(f["seed_diameter_mm"] - true[2]),
                abs(f["diameter_mm"] - true[2]),
                abs(f["gaussian_scenario_diameter_mm"] - true[2])
                if f["gaussian_scenario_diameter_mm"] is not None
                else np.nan,
            ]
            (errors if i < 10 else noisy).append(row)
        missed += len(TARGETS) - len(matched)
    for title, group in (("exact anchors", errors), ("noisy anchors", noisy)):
        print(
            title,
            len(group),
            "MAE mm: seed/refined center, seed/refined/scenario diameter",
            np.nanmean(group, axis=0),
            "P95",
            np.nanquantile(group, 0.95, axis=0),
        )
    print("missed", missed, "missing scenario", np.isnan([*errors, *noisy]).sum())
    assert missed <= 5
    before, after, d0, d1, gaussian = np.mean(errors, axis=0)
    assert gaussian < d1 and np.isfinite(noisy).all()
    assert after < before and d1 < d0 and d1 < 0.10
    assert np.quantile(noisy, 0.95, axis=0)[1] < 0.14
    negative = base / "negative"
    negative.mkdir()
    out = negative / "report"
    out.mkdir()
    o = scene(negative, 10, negative=True)
    result = holes(o, out)
    assert not result["features"] and result["rejected"]
    assert not list(csv.DictReader(Path(result["csv"]).read_text().splitlines()))
    b = np.array(o["checks"])
    wrong = b.copy()
    wrong[-1, 2] += 2
    bad = [
        {"checks": wrong.tolist()},
        {"checks": [o["anchors"][0], o["checks"][1]]},
        {"checks": [o["checks"][0]] * 2},
        {"checks": [o["checks"][1]]},
        {"anchors": [o["anchors"][i] for i in (0, 2, 4, 1)]},
        {"max_check_mm": float("nan")},
        {"max_check_mm": float("inf")},
        {"max_check_mm": 5.1},
        {"diameter_mm": [5, float("inf")]},
        {"coplanar": None},
        {"coplanar": False},
        {"diameter_mm": [2, 1]},
    ]
    for patch in bad:
        try:
            holes({**o, **patch}, out)
        except ValueError:
            continue
        raise AssertionError(patch)
    # Very wide diameter bounds and the maximum gate must not turn
    # concentric annuli or competing concentric edges into trusted rims.
    rings = np.full((500, 500), 220, np.uint8)
    for x, y, outer, inner in (
        (125, 125, 30, 220),
        (375, 125, 75, 220),
        (125, 375, 110, 22),
        (375, 375, 150, 22),
    ):
        cv.circle(rings, (x, y), 80, outer, -1)
        cv.circle(rings, (x, y), 50, inner, -1)
    work = base / "rings"
    work.mkdir()
    target = work / "report"
    target.mkdir()
    pattern = {
        "views": [{"path": save(work, "rings.png", rings)}],
        "anchors": [
            [10, 10, 0, 0],
            [490, 10, 48, 0],
            [490, 490, 48, 48],
            [10, 490, 0, 48],
        ],
        "checks": [[20, 190, 1, 18], [370, 190, 36, 18]],
        "coplanar": True,
        "diameter_mm": [0.5, 10000],
        "max_check_mm": 5,
    }
    report = holes(pattern, target)
    assert not report["features"] and len(report["rejected"]) >= 4
    print("Rejected invalid calibration, poor geometry and distractors")


def stress(base):
    """Matched camera conditions, new poses, out-of-model image response."""
    for mode in ("standard", "jpeg", "anisotropic", "bright", "dark"):
        errors = []
        for i in range(0, 20, 2):
            case = base / f"{mode}-{i}"
            case.mkdir()
            out = case / "report"
            out.mkdir()
            opt = scene(case, i, noise=0.12, mode=mode, seed=58201)
            result = holes(opt, out)
            seen = set()
            for f in result["features"]:
                dist = np.linalg.norm(TARGETS[:, :2] - f["center_mm"], axis=1)
                k = dist.argmin()
                assert k not in seen and dist[k] < 0.4, (mode, i, f)
                seen.add(k)
                actual = TARGETS[k, 2]
                alternate = f["gaussian_scenario_diameter_mm"]
                errors.append(
                    [
                        dist[k],
                        abs(f["diameter_mm"] - actual),
                        abs(alternate - actual) if alternate is not None else np.nan,
                    ]
                )
        print(
            mode,
            len(errors),
            "of 50. Center, diameter, scenario MAE mm",
            np.nanmean(errors, axis=0),
            "missing scenario",
            np.isnan(errors).sum(),
            flush=True,
        )
        # Gamma and anisotropy are stressors outside the correction model.
        if mode == "standard":
            assert (
                len(errors) >= 45
                and np.nanmean(errors, axis=0)[2] < np.mean(errors, axis=0)[1]
            )


if __name__ == "__main__":
    cv.setNumThreads(1)
    with tempfile.TemporaryDirectory() as t:
        if "--stress" in sys.argv:
            stress(Path(t))
        else:
            run(Path(t))
