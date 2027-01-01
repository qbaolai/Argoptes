"""RC18. Repeated measurements of a noisy synthetic plate across three poses."""

import sys
import tempfile
from pathlib import Path

import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import eyes11 as e
from eyes10 import save


def truth(seed):
    n = 6 + seed % 3
    angle = np.arange(n) * (2 * np.pi / n) + np.deg2rad(seed * 7)
    return np.c_[4 + 36 * np.cos(angle), -3 + 36 * np.sin(angle), np.full(n, 10)]


def render(scene_dir, seed, view, *, occluded=False):
    """Save a synthetic exposure. Return options for the holes action."""
    scene_dir = Path(scene_dir)
    scene_dir.mkdir(exist_ok=True, parents=True)
    rng = np.random.default_rng(17294 + seed * 3 + view)
    w, h, s = 860, 760, 4
    tilt = ((-33, 12, -6), (14, -29, 7), (25, 23, 14))[view]
    rotation = cv.Rodrigues(np.deg2rad(tilt + rng.normal(0, 2, 3)))[0]
    t = np.r_[rng.uniform(-3, 3, 2), rng.uniform(310, 400)]
    f = t[2] * (3.9 + view * 0.16)
    camera = np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]])
    H = camera @ np.c_[rotation[:, :2], t]
    inverse = np.linalg.inv(H)

    def project(xy):
        uv = np.c_[xy, np.ones(len(xy))] @ H.T
        return uv[:, :2] / uv[:, 2:]

    def calibration(xy):
        return np.c_[project(xy) + rng.normal(0, 0.2, (len(xy), 2)), xy].tolist()

    def pixels(xy):
        return np.rint((project(xy) + 0.5) * s - 0.5).astype(np.int32)

    anchors = [[x, y] for x in (-62, 0, 62) for y in (-55, 55)]
    checks = [[-58, 4], [57, 31], [24, -48]]
    im = np.full((s * h, s * w), 72, np.uint8)
    corners = [[-69, -62], [69, -62], [69, 62], [-69, 62]]
    cv.fillConvexPoly(im, pixels(corners), 208)
    for x, y in pixels(anchors + checks):
        cv.drawMarker(im, (x, y), 48, cv.MARKER_CROSS, 14 * s, s)
    for k, (x, y, diameter) in enumerate(truth(seed)):
        # Sample the analytic circle in the plane at subpixel ray intersections.
        square = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]]) * diameter / 2
        bounds = pixels(square + [x, y])
        x0, y0 = bounds.min(axis=0) - 1
        x1, y1 = bounds.max(axis=0) + 2
        u, v = np.meshgrid(np.arange(x0, x1), np.arange(y0, y1))
        uv = (np.c_[u.ravel(), v.ravel()] + 0.5) / s - 0.5
        world = np.c_[uv, np.ones(len(uv))] @ inverse.T
        delta = world[:, :2] / world[:, 2:] - [x, y]
        mask = (delta**2).sum(axis=1) <= (diameter / 2) ** 2
        if occluded and k == 0:
            mask &= delta[:, 0] < 0
        im[v.ravel()[mask], u.ravel()[mask]] = 19
    im = cv.resize(im, (w, h), interpolation=cv.INTER_AREA)
    im = cv.GaussianBlur(im, (0, 0), rng.uniform(0.65, 1.4))
    im = np.clip(
        im + np.linspace(-16, 16, w) + rng.normal(0, 3, im.shape), 0, 255
    ).astype(np.uint8)
    name = f"plate-{seed}-{view}" + ("-partial" if occluded else "") + ".png"
    return {
        "views": [{"path": save(scene_dir, name, im)}],
        "anchors": calibration(anchors),
        "checks": calibration(checks),
        "diameter_mm": [7, 14],
        "max_check_mm": 0.38,
        "coplanar": True,
    }


def ordered(report, target):
    """Associate each measured center to the nearest known location for scoring."""
    points = np.array([[*f["center_mm"], f["diameter_mm"]] for f in report["features"]])
    distances = np.linalg.norm(points[:, None, :2] - target[:, :2], axis=2)
    idx = distances.argmin(axis=0)
    assert len(points) == len(target) == len(set(idx)), report.get("reason")
    assert max(distances.min(axis=0)) < 0.3
    return points[idx]


def errors(data, target):
    return np.column_stack(
        (
            np.linalg.norm(data[:, :2] - target[:, :2], axis=1),
            abs(data[:, 2] - target[:, 2]),
        )
    )


def reject(o):
    try:
        e.run("pattern", o)
    except ValueError:
        return
    raise AssertionError("Invalid evidence accepted")


def run(base):
    cv.setNumThreads(1)
    e.ROOT = base / "results"
    single, fused, pcd = [], [], []
    for seed in range(9):
        target = truth(seed)
        obs = [e.run("holes", render(base, seed, v)) for v in range(3)]
        receipts = [r["receipt"] for r in obs]
        options = {
            "receipts": receipts,
            "same_xy_frame": True,
            "limit_mm": 0.3,
            "match_mm": 1,
        }
        report = e.run("pattern", options)
        assert report["status"] == "review"
        assert report["reason"] == "REPEATED_RIMS", (seed, report["issues"])
        assert set(report["output_sha256"]) == {
            "map1.png",
            "map2.png",
            "map3.png",
            "pattern.csv",
            "correspondence.csv",
        }
        measurements = np.stack([ordered(r, target) for r in obs])
        mean = ordered(report, target)
        np.testing.assert_allclose(mean, measurements.mean(axis=0), rtol=0, atol=1e-9)
        brief = e.run("brief", {"receipt": report["receipt"]})
        assert not brief["cad_write"]
        assert brief["layout_hypothesis"]["status"] == "candidate"
        for f in report["features"]:
            assert f["layers"] == ["map1", "map2", "map3"]
            group = []
            for view, name in zip(obs, f["observed_ids"], strict=True):
                row = next(v for v in view["features"] if v["id"] == name)
                group.append([*row["center_mm"], row["diameter_mm"]])
            np.testing.assert_allclose(
                np.mean(group, axis=0),
                [*f["center_mm"], f["diameter_mm"]],
                rtol=0,
                atol=1e-9,
            )
        single.append([errors(view, target) for view in measurements])
        fused.append(errors(mean, target))
        layout = report["layout"]
        assert layout["status"] == "candidate", (seed, layout)
        assert layout["station_count"] == len(target)
        pcd.append(abs(layout["pcd_mm"] - 72))
        assert np.linalg.norm(np.subtract(layout["center_mm"], [4, -3])) < 0.1
        if seed == 2:
            reject(dict(options, same_xy_frame=False))
            reject(dict(options, receipts=receipts[:1]))
            reject(dict(options, receipts=receipts[:1] * 2))
            # Reprocess the exact same source into a distinct report.
            duplicate = e.run("holes", render(base, seed, 0))
            reject(dict(options, receipts=[receipts[0], duplicate["receipt"]]))
            partial = e.run("holes", render(base, seed, 2, occluded=True))
            assert len(partial["features"]) == len(target) - 1
            for group in (
                receipts[:2] + [partial["receipt"]],
                [partial["receipt"]] + receipts[:2],
            ):
                result = e.run("pattern", dict(options, receipts=group))
                assert result["reason"] == "PARTIAL_OR_CONFLICT"
                assert result["layout"]["status"] == "unresolved"
                ordered(result, target[1:])
            # A shifted but internally consistent third datum must never be averaged away.
            shifted = render(base, seed, 2)
            for row in shifted["anchors"] + shifted["checks"]:
                row[2] += 0.6
            other = e.run("holes", shifted)
            result = e.run(
                "pattern", dict(options, receipts=receipts[:2] + [other["receipt"]])
            )
            assert result["layout"]["status"] == "unresolved"
            assert not result["features"]
            # A changed upstream artifact must invalidate the derived receipt.
            evidence = Path(receipts[-1]["report"]).with_name("edges.csv")
            raw = evidence.read_bytes()
            try:
                evidence.write_bytes(raw + b"tamper")
                e.run("brief", {"receipt": report["receipt"]})
            except ValueError:
                pass
            else:
                raise AssertionError("Modified upstream evidence accepted")
            finally:
                evidence.write_bytes(raw)
    all_views = np.concatenate(single, axis=1)
    aggregate = np.concatenate(fused)
    print(
        f"{len(aggregate)} holes, three views each. Mean absolute center and diameter errors (mm)"
    )
    print(
        "All single views",
        all_views.mean(axis=(0, 1)),
        "first only",
        all_views[0].mean(axis=0),
    )
    print("Fused", aggregate.mean(axis=0), "PCD MAE", np.mean(pcd), "PCD max", max(pcd))
    print("Number improved vs first", (aggregate < all_views[0]).sum(axis=0))
    print(
        "Seeds with improved average vs first",
        sum(
            (a.mean(axis=0) < b[0].mean(axis=0))
            for a, b in zip(fused, single, strict=True)
        ),
    )
    assert aggregate[:, 0].mean() < 0.85 * all_views[:, :, 0].mean()
    assert np.max(pcd) < 0.15


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
