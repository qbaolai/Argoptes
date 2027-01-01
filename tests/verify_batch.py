"""RC19. Synthetic flush target, A4 XY center (105,148.5), PCD 88, diameter 10 mm.

Generate actual camera pixels from the eight marker codes. No pixel controls or
truth points are supplied to the measurement workflow. The print assertion is
specific to the exact physical dimensions of this simulated plane.
"""

import json
import sys
import tempfile
from pathlib import Path

import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import eyes11 as e
from eyes10 import save
from sensors10 import ORIGINS

CENTER = np.array([105, 148.5])


def truth(seed):
    count = 6 + seed % 3
    angle = np.deg2rad(seed * 11) + np.arange(count) * 2 * np.pi / count
    return np.c_[CENTER + np.c_[np.cos(angle), np.sin(angle)] * 44, np.full(count, 10)]


def render(directory, seed, view, *, fault=""):
    """Create one exposure from view 0, 1 or 2 and return its holes options."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(38021 + 3 * seed + view)
    w, h, s = 1220, 1570, 4
    tilt = [(-27, 9, -5), (7, -29, 4), (19, 18, -7)][view]
    rot = cv.Rodrigues(np.deg2rad(tilt + rng.normal(0, 1, 3)))[0]
    distance = rng.uniform(530, 680)
    focal = distance * rng.uniform(3.9, 4.15)
    K = np.array([[focal, 0, w / 2], [0, focal, h / 2], [0, 0, 1]])
    t = np.r_[rng.uniform(-3, 3, 2), distance] - rot[:, :2] @ CENTER
    projection = K @ np.c_[rot[:, :2], t]
    # Use integer supersample centers, aligned to camera pixel centers.
    H = np.array([[s, 0, (s - 1) / 2], [0, s, (s - 1) / 2], [0, 0, 1]]) @ projection
    inverse = np.linalg.inv(H)

    def px(points):
        uv = np.c_[points, np.ones(len(points))] @ H.T
        return np.rint(uv[:, :2] / uv[:, 2:]).astype(np.int32)

    im = np.full((s * h, s * w), 73, np.uint8)
    cv.fillConvexPoly(im, px([[0, 0], [210, 0], [210, 297], [0, 297]]), 226)
    # Two scale bars are present, with text omitted.
    for p, q in [([55, 48], [155, 48]), ([24, 158], [24, 258])]:
        cv.line(im, *px([p, q]), 26, 3)
    ar = cv.aruco
    dictionary = ar.getPredefinedDictionary(ar.DICT_4X4_50)
    for i, origin in enumerate(ORIGINS):
        if (fault == "missing" and i >= 3) or (
            fault == "five" and i not in (0, 1, 2, 4, 6)
        ):
            continue
        code = ar.generateImageMarker(dictionary, i, 6)
        shift = [2.4, 0] if fault == "offset" and i == 1 else [0, 0]
        for v, u in np.argwhere(code == 0):
            corner = np.add(origin, shift) + [4 * u, 4 * v]
            quad = [[0, 0], [4, 0], [4, 4], [0, 4]] + corner
            cv.fillConvexPoly(im, px(quad), 17)
    for x, y, d in truth(seed):
        bounds = px(np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]]) * (d / 2) + [x, y])
        x0, y0 = bounds.min(axis=0) - 2
        x1, y1 = bounds.max(axis=0) + 3
        u, v = np.meshgrid(np.arange(x0, x1), np.arange(y0, y1))
        rays = np.c_[u.ravel(), v.ravel(), np.ones(u.size)] @ inverse.T
        xy = rays[:, :2] / rays[:, 2:]
        inside = ((xy - [x, y]) ** 2).sum(axis=1) <= (d / 2) ** 2
        im[v.ravel()[inside], u.ravel()[inside]] = 24
    im = cv.resize(im, (w, h), interpolation=cv.INTER_AREA)
    if fault == "distortion":
        grid = np.indices((h, w), np.float32)[::-1].transpose(1, 2, 0).copy()
        distortion = np.array([-0.25, 0.03, 0.001, -0.001, 0])
        (directory / f"camera-{seed}-{view}.json").write_text(
            json.dumps(
                {"K": K.tolist(), "size": [w, h], "distortion": distortion.tolist()}
            ),
            encoding="utf8",
        )
        ideal = cv.undistortPoints(grid.reshape(-1, 1, 2), K, distortion, P=K)
        im = cv.remap(im, ideal.reshape(h, w, 2), None, cv.INTER_LINEAR, borderValue=73)
    im = cv.GaussianBlur(im, (0, 0), rng.uniform(0.7, 1.1))
    im = np.clip(
        im + np.linspace(-8, 8, w) + rng.normal(0, 2.1, im.shape), 0, 255
    ).astype(np.uint8)
    path = save(directory, f"target-{seed}-{view}{fault}.png", im)
    return {
        "views": [{"path": path}],
        "coplanar": True,
        "target": True,
        "print_verified": True,
        "diameter_mm": [7, 14],
    }


def score(report, expected):
    rows = np.array([[*r["center_mm"], r["diameter_mm"]] for r in report["features"]])
    assert len(rows) == len(expected)
    distances = np.linalg.norm(rows[:, None, :2] - expected[:, :2], axis=2)
    idx = distances.argmin(axis=0)
    assert len(set(idx)) == len(expected)
    return np.c_[distances.min(axis=0), abs(rows[idx, 2] - expected[:, 2])]


def run(directory):
    cv.setNumThreads(1)
    e.ROOT = directory / "reports"
    fused, single, pcd, checks = [], [], [], []
    for seed in range(6):
        expected = truth(seed)
        captures = [render(directory, seed, v) for v in range(3)]
        opts = {
            "captures": captures,
            "same_xy_frame": True,
            "limit_mm": 0.40,
            "match_mm": 1.0,
        }
        report = e.run("pattern", opts)
        assert report["reason"] == "REPEATED_RIMS", (seed, report["issues"])
        layout = report["layout"]
        assert layout["status"] == "candidate" and layout["station_count"] == len(
            expected
        )
        assert np.linalg.norm(np.subtract(layout["center_mm"], CENTER)) < 0.08
        fused.append(score(report, expected))
        pcd.append(abs(layout["pcd_mm"] - 88))
        assert len(report["parent_receipts"]) == 3
        for receipt, cap in zip(report["parent_receipts"], captures, strict=True):
            doc = json.loads(Path(receipt["report"]).read_text(encoding="utf8"))
            # Hosted Windows runners may supply TEMP through an 8.3 alias.
            original = Path(cap["views"][0]["path"])
            recorded = Path(doc["input"]["views"][0]["path"])
            assert recorded.is_absolute() and recorded == original.resolve(strict=True)
            assert recorded.samefile(original)
            assert "anchors" not in doc["input"] and "checks" not in doc["input"]
            observation = doc["result"]
            assert observation["action"] == "holes"
            control = observation["target_controls"]
            assert len(control["used_ids"]) == 6 and len(control["held_ids"]) == 2
            assert set(control["used_ids"] + control["held_ids"]) == set(range(8))
            assert len(control["anchors"]) == 24 and len(control["checks"]) == 8
            checks.append(observation["max_check_mm"])
            single.append(score(observation, expected))
        if seed != 2:
            continue
        # Existing receipts reproduce the batch output without recapturing.
        replay = e.run(
            "pattern",
            {k: v for k, v in opts.items() if k != "captures"}
            | {"receipts": report["parent_receipts"]},
        )
        assert (
            replay["features"] == report["features"]
            and replay["layout"] == report["layout"]
        )
        assert (
            e.run("brief", {"receipt": report["receipt"]})["reason"] == report["reason"]
        )

        def reject(bad, opts=opts, captures=captures):
            try:
                e.run("pattern", dict(opts, captures=[bad, *captures[1:]]))
            except ValueError as exc:
                print("Refused:", exc)
                return
            raise AssertionError("Invalid target accepted")

        reject({k: v for k, v in captures[0].items() if k != "print_verified"})
        reject(dict(captures[0], anchors=control["anchors"]))
        reject(dict(captures[0], checks=control["checks"]))
        reject(render(directory, seed, 0, fault="missing"))
        reject(render(directory, seed, 0, fault="offset"))
        partial = e.run("holes", render(directory, seed, 0, fault="five"))
        assert len(partial["target_controls"]["held_ids"]) == 1
        assert len(partial["target_controls"]["used_ids"]) == 4
        score(partial, expected)
        distorted = render(directory, seed, 0, fault="distortion")
        reject(distorted)
        distorted["views"][0]["camera"] = str(directory / f"camera-{seed}-0.json")
        corrected = e.run("pattern", dict(opts, captures=[distorted, *captures[1:]]))
        assert corrected["layout"]["status"] == "candidate"
        corrected_error = score(corrected, expected)
        assert np.max(corrected_error) < 0.15
        print(
            "With known lens model, corrected batch mean absolute XY and diameter errors",
            corrected_error.mean(axis=0),
        )
    fused = np.concatenate(fused)
    single = np.concatenate(single)
    print(
        f"{len(fused)} fused rims from {len(single)} detections. Mean absolute center and diameter errors in mm"
    )
    print(
        "Single",
        single.mean(axis=0),
        "fused",
        fused.mean(axis=0),
        "fused max",
        fused.max(axis=0),
    )
    print("PCD MAE and max", np.mean(pcd), max(pcd), "worst held corner", max(checks))
    assert fused[:, 0].mean() < single[:, 0].mean()
    assert np.max(fused) < 0.1 and max(pcd) < 0.1 and max(checks) < 0.25


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
