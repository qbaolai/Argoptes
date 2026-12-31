"""Sample local edge profiles. Coordinates are decoded pixels unless specified."""

import csv
import hashlib
import math
import re

import cv2 as cv
import numpy as np
from scipy.optimize import least_squares

from eyes10 import check, frame, points, save


def snap(gray, seeds, normals, radius):
    offsets = np.arange(-radius, radius + 0.1, 0.25)
    grid = seeds[:, None, :] + normals[:, None, :] * offsets[None, :, None]
    check(
        np.all((grid >= 0) & (grid < np.array(gray.shape[::-1]) - 1)),
        "Search strip outside image",
    )
    profiles = cv.remap(gray, grid.astype("f"), None, cv.INTER_LINEAR)
    gradient = np.abs(np.gradient(profiles, 0.25, axis=1))
    peak = gradient.argmax(1)
    j = np.arange(len(seeds))
    good = (peak >= 4) & (peak < len(offsets) - 4) & (gradient[j, peak] > 9)
    # Centroid over a local derivative lobe avoids quarter-pixel quantisation.
    weights = gradient * (np.abs(np.arange(len(offsets)) - peak[:, None]) <= 6)
    shift = weights @ offsets / np.maximum(weights.sum(1), 1e-8)
    for _ in range(4):
        weights = gradient * np.exp(-0.5 * ((offsets - shift[:, None]) / 1.25) ** 2)
        shift = weights @ offsets / np.maximum(weights.sum(1), 1e-8)
    return seeds + normals * shift[:, None], good


def fit(gray, item, radius):
    a, b = points([item["a"], item["b"]], 2, 2)
    length = np.linalg.norm(b - a)
    check(length > 2 * radius + 2, "Increase seed separation")
    axis = (b - a) / length
    kind = item.get("kind", "gap")
    check(kind in ("gap", "circle", "ellipse"), "Unknown feature")
    if kind == "gap":
        normal = np.array([-axis[1], axis[0]])
        span = float(item.get("span_px", 20))
        check(6 <= span <= 400, "Invalid strip length")
        seeds = np.vstack(
            [p + np.linspace(-span / 2, span / 2, 41)[:, None] * normal for p in (a, b)]
        )
        pts, good = snap(gray, seeds, np.tile(axis, (len(seeds), 1)), radius)

        def residual(v):
            return (pts - a) @ axis - np.repeat(v[:2], 41) - ((pts - a) @ normal) * v[2]

        init = [0, length, 0]

        def geometry(v):
            n = axis - v[2] * normal
            return a + v[:2, None] * n / (n @ n)
    else:
        center = (a + b) / 2
        t = np.linspace(0, 2 * np.pi, 128, endpoint=False)
        unit = np.c_[np.cos(t), np.sin(t)]
        minor = float(item.get("minor_px", length)) if kind == "ellipse" else length
        check(2 * radius < minor <= length, "Invalid minor diameter")
        rot = np.array([axis, [-axis[1], axis[0]]])
        seeds = center + unit * [length / 2, minor / 2] @ rot
        normals = unit / [length, minor] @ rot
        normals /= np.linalg.norm(normals, axis=1)[:, None]
        pts, good = snap(gray, seeds, normals, radius)
        init = [*center, length / 2]
        if kind == "ellipse":
            init.extend([minor / 2, math.atan2(*axis[::-1])])

        def axes(v):
            theta = v[4] if len(v) > 3 else math.atan2(*axis[::-1])
            return np.array(
                [
                    [math.cos(theta), math.sin(theta)],
                    [-math.sin(theta), math.cos(theta)],
                ]
            )

        def residual(v):
            radii = v[2:4] if len(v) > 3 else v[2]
            return (np.linalg.norm((pts - v[:2]) @ axes(v).T / radii, axis=1) - 1) * v[
                2
            ]

        def geometry(v):
            return v[:2] + np.array([-1, 1])[:, None] * v[2] * axes(v)[0]

    def coverage(mask):
        check(
            all(
                part.mean() >= 0.55
                for part in np.split(mask, 2 if kind == "gap" else 8)
            ),
            "Insufficient edge coverage",
        )

    coverage(good)
    model = least_squares(
        lambda v: residual(v)[good], init, loss="soft_l1", f_scale=0.35
    )
    keep = good & (abs(residual(model.x)) < 1.2)
    coverage(keep)
    model = least_squares(lambda v: residual(v)[keep], model.x)
    v = model.x
    check(model.success and np.max(abs(model.fun)) < 1.5, "Unstable fit")
    if kind == "gap":
        check(abs(v[2]) < 0.25 and v[1] > v[0], "Check edge direction")
        curve = np.vstack(
            [
                a
                + np.array([-span / 2, span / 2])[:, None] * (normal + v[2] * axis)
                + s * axis
                for s in v[:2]
            ]
        )
    else:
        if kind == "ellipse" and v[3] > v[2]:
            v[2], v[3] = v[3], v[2]
            v[4] += np.pi / 2
        check(v[2] > 0 and (kind == "circle" or v[3] > 0), "Invalid radius")
        curve = v[:2] + unit * (v[2:4] if kind == "ellipse" else v[2]) @ axes(v)
    ends = geometry(v)
    if np.dot(ends[1] - ends[0], axis) < 0:
        ends = ends[::-1]
    check(
        np.max(np.linalg.norm(ends - [a, b], axis=1)) <= radius + 1,
        "Fit moved beyond search",
    )
    err = residual(v)
    return ends, pts, keep, err, curve


def metric(o, k, d):
    if "anchors" in o:
        check(
            k is not None and "reference" not in o,
            "Use camera profile with board anchors only",
        )
        a = points(o["anchors"], 6, 4)
        b = points(o["checks"], 2, 4)
        check(
            len(np.unique(a[:, 2:], axis=0)) == len(a)
            and len(np.unique(b[:, 2:], axis=0)) == len(b)
            and np.min(np.linalg.norm(a[:, None, 2:] - b[None, :, 2:], axis=2)) > 1e-6,
            "Repeated board coordinates",
        )

        def world(rows):
            return np.c_[rows[:, 2:], np.zeros(len(rows))]

        check(
            np.linalg.matrix_rank(a[:, 2:] - a[:, 2:].mean(0)) == 2
            and np.min(np.linalg.norm(a[:, None, :2] - b[None, :, :2], axis=2)) > 2,
            "Degenerate board or reused pixels",
        )
        ok, r, t = cv.solvePnP(world(a), a[:, :2].copy(), k, d)
        check(ok, "Board pose failed")
        R = cv.Rodrigues(r)[0]
        C = -R.T @ t.ravel()
        limit = float(o.get("limit_px", 1.5))

        def errors(rows):
            check(np.all(world(rows) @ R[2] + t[2, 0] > 0), "Board behind lens")
            return np.linalg.norm(
                cv.projectPoints(world(rows), r, t, k, d)[0][:, 0] - rows[:, :2], axis=1
            )

        train, test = errors(a), errors(b)
        check(
            0 < limit <= 10 and max(train.max(), test.max()) <= limit,
            "Board or check residual too high",
        )

        def convert(p, z):
            check(0 <= z < abs(C[2]), "Height must be between board and camera")
            rays = (
                np.c_[
                    cv.undistortPoints(p.reshape(-1, 1, 2), k, d)[:, 0], np.ones(len(p))
                ]
                @ R
            )
            check(
                np.all(rays[:, 2] * np.sign(C[2]) < -0.01), "Invalid viewing direction"
            )
            return (C + rays * ((np.sign(C[2]) * z - C[2]) / rays[:, 2, None]))[:, :2]

        return convert, dict(
            pose=dict(R=R.tolist(), center_mm=C.tolist()),
            anchor_errors_px=train.tolist(),
            check_errors_px=test.tolist(),
        )
    check(k is None, "Use board anchors with lens calibration")
    ref = o["reference"]
    a, b = points([ref["a"], ref["b"]], 2, 2)
    n = math.dist(a, b)
    mm = float(ref["mm"])
    check(n >= 1 and 0 < mm < 1e8, "Invalid scale")
    return lambda p, z: p * mm / n, dict(
        scale_px_per_mm=n / mm, reference=[a.tolist(), b.tolist()]
    )


def fit2d(o, out):
    check(
        len(o["views"]) == 1 and 1 <= len(o["features"]) <= 24,
        "One view and 1-24 features",
    )
    im, k, d, _ = frame(o["views"][0])
    gray = cv.GaussianBlur(cv.cvtColor(im, cv.COLOR_BGR2GRAY).astype("f"), (5, 5), 0.9)
    from eyes10 import inside

    from multiscale import board_map, multiple, draw

    check(
        sum(key in o for key in ("reference", "references", "charuco", "anchors")) == 1,
        "Choose exactly one calibration plane",
    )
    if "charuco" in o or "references" in o:
        check(k is None, "Use calibrated anchors for lens profiles")
        convert, cal = (
            board_map(im, o["charuco"])
            if "charuco" in o
            else multiple(im, o["references"])
        )
    else:
        if "anchors" in o:
            for key in ("anchors", "checks"):
                inside(points(o[key], 1, 4)[:, :2], im.shape[1], im.shape[0])
        else:
            inside(
                points([o["reference"]["a"], o["reference"]["b"]], 2, 2),
                im.shape[1],
                im.shape[0],
            )
        convert, cal = metric(o, k, d)
    failed = cal.get("failed", False)
    rows = []
    seen = set()
    files = []
    samples = []
    for i, item in enumerate(o["features"], 1):
        name = item["id"]
        check(
            re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,23}", name) and name not in seen,
            "Invalid or duplicate id",
        )
        seen.add(name)
        radius = int(item.get("search_px", 5))
        check(2 <= radius <= 32, "Invalid search radius")
        ends, pts, keep, err, curve = fit(gray, item, radius)
        z = float(item.get("height_mm", 0))
        check(not z or "pose" in cal, "Height requires calibrated pose")
        if "hull" in cal:
            check(
                all(
                    cv.pointPolygonTest(np.array(cal["hull"], "f"), tuple(pt), False)
                    >= 0
                    for pt in ends
                ),
                "Outside calibrated board region",
            )
        xy = convert(ends, z)
        length = math.dist(*xy)
        rms = float(np.sqrt(np.mean(err[keep] ** 2)))
        sd = float(o.get("point_sd_px", 0.5))
        frac = float(o.get("scale_sd_fraction", 0))
        check(0 < sd <= 100 and 0 <= frac <= 1, "Invalid uncertainty")
        jac = []
        for shift in np.eye(4).reshape(4, 2, 2) * 0.01:
            jac.append(
                (
                    math.dist(*convert(ends + shift, z))
                    - math.dist(*convert(ends - shift, z))
                )
                / 0.02
            )
        if "reference" in cal:
            frac = math.hypot(frac, math.sqrt(2) * sd / math.dist(*cal["reference"]))
        if "spread" in cal:
            frac = math.hypot(
                frac, cal["spread"], math.sqrt(2) * sd / cal["shortest_px"]
            )
        sigma = math.hypot(np.linalg.norm(jac) * max(sd, rms), length * frac)
        cad = item.get("cad_mm")
        check(
            cad is None or type(cad) in (float, int) and 0 < cad < 1e8,
            "Invalid CAD value",
        )
        check(
            np.all((ends >= 0) & (ends < np.array(im.shape[1::-1]))),
            "Fit outside frame",
        )
        if "reference" in cal:
            ref_fields = dict(
                ref_ax=cal["reference"][0][0],
                ref_ay=cal["reference"][0][1],
                ref_bx=cal["reference"][1][0],
                ref_by=cal["reference"][1][1],
                ref_mm=o["reference"]["mm"],
            )
        else:
            ref_fields = {}
        rows.append(
            dict(
                **ref_fields,
                calibration_status="failed" if failed else "review",
                scale_px_per_mm=cal.get("scale_px_per_mm"),
                id=name,
                kind=item.get("kind", "gap"),
                ax=ends[0, 0],
                ay=ends[0, 1],
                bx=ends[1, 0],
                by=ends[1, 1],
                height_mm=z,
                estimate_mm=length,
                conditional_sd_mm=sigma,
                rms_px=rms,
                used=int(keep.sum()),
                total=len(pts),
                cad_mm=cad,
                delta_mm=None if cad is None else length - cad,
            )
        )
        page = im.copy()
        if "lines" in cal:
            draw(page, cal)

        def line(pair, color):
            cv.line(page, *np.rint(pair).astype(int), color, 2, cv.LINE_AA)

        if "reference" in cal:
            line(cal["reference"], (30, 180, 255))
        if "pose" in cal:
            for key, color in [("anchors", (30, 180, 255)), ("checks", (230, 90, 230))]:
                for u, v, *_ in o[key]:
                    cv.drawMarker(
                        page, (round(u), round(v)), color, cv.MARKER_CROSS, 12, 2
                    )
        for j, (p, ok, e) in enumerate(zip(pts, keep, err)):
            samples.append([name, j, *p, int(ok), e])
            cv.circle(
                page,
                tuple(np.rint(p).astype(int)),
                2,
                (50, 240, 80) if ok else (30, 40, 255),
                -1,
            )
        if len(curve) == 4:
            for pair in np.split(curve, 2):
                line(pair, (245, 130, 30))
        else:
            cv.polylines(page, [np.rint(curve).astype("i")], True, (245, 130, 30), 1)
        line(ends, (245, 255, 0))
        for p in ends:
            cv.circle(page, tuple(np.rint(p).astype(int)), 5, (245, 255, 0), 2)
        page = cv.copyMakeBorder(
            page,
            0,
            102,
            0,
            max(0, 1000 - page.shape[1]),
            cv.BORDER_CONSTANT,
            value=(44, 32, 18),
        )
        extra = f"CAD delta {length - cad:+.3f} mm" if cad else "No CAD reference"
        scale = (
            f"{cal['scale_px_per_mm']:.4f} px/mm"
            if "scale_px_per_mm" in cal
            else f"Board check max {cal['check_max_px']:.2f} px"
            if "hull" in cal
            else f"Calibrated plane Z={z:g} mm"
        )
        if failed:
            extra = "FAILED BOARD CHECK - DIAGNOSTIC ONLY"
        for j, msg in enumerate(
            [
                f"{name}   {length:.3f} mm   conditional SD {sigma:.3f} mm   {extra}",
                f"{scale}   |   {keep.sum()}/{len(pts)} samples   RMS {rms:.3f} px",
                "Cyan endpoints   Blue fit   Red rejected   |   Check pose and scale independently",
            ]
        ):
            cv.putText(
                page,
                msg,
                (14, im.shape[0] + 27 + 32 * j),
                0,
                0.65,
                (240, 240, 240),
                1,
                cv.LINE_AA,
            )
        files.append(save(out, f"map{i}.png", page))
        if i == 1:
            files.append(save(out, "survey.jpg", page))
    for filename, header, data in [
        ("points.csv", rows[0].keys(), [r.values() for r in rows]),
        ("residuals.csv", ["id", "index", "x", "y", "used", "residual_px"], samples),
    ]:
        with (out / filename).open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(header)
            writer.writerows(data)
        files.append(str(out / filename))
    from pathlib import Path

    return dict(
        rows=rows,
        calibration=cal,
        status="review",
        issues=["Board check failed. Diagnostic only."] if failed else [],
        sheet=files[1],
        maps=[f for f in files if f.endswith(".png")],
        output_sha256={
            Path(f).name: hashlib.sha256(Path(f).read_bytes()).hexdigest()
            for f in files
        },
        warning="Conditional SD excludes pose, height, lens and unmodelled systematic errors",
    )
