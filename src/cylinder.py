"""Circular cylinders in contact with a known support. No CAD priors."""

import csv
from pathlib import Path
import numpy as np
import cv2 as cv
from eyes10 import check, frame, inside, points, save
from fit2d import metric


def unit(x):
    n = np.linalg.norm(x)
    check(np.isfinite(n) and n > 1e-9, "Degenerate direction")
    return x / n


def solve(sides, K, d, R, C, ends=None, limit=2.0):
    """World Z=0 is the contact plane. R maps world vectors into camera coordinates."""
    H = abs(C[2])
    up = np.array([0.0, 0.0, np.sign(C[2])])

    def rays(p):
        q = cv.undistortPoints(p.astype(float).reshape(-1, 1, 2), K, d)[:, 0]
        a = np.c_[q, np.ones(len(q))] @ R
        check(np.all(a @ up < -0.01), "Near horizon or behind camera")
        return a

    all_sets = [rays(p) for p in sides]
    masks = []
    for a in all_sets:
        check(
            3 <= len(a) <= 512 and len(np.unique(a, axis=0)) == len(a),
            "Need 3-512 distinct samples per side",
        )
        # Deterministic least-median plane hypothesis in undistorted pixels.
        idx = np.linspace(0, len(a) - 1, min(32, len(a)), dtype=int)
        i, j = np.triu_indices(len(idx), 1)
        candidates = np.cross(a[idx[i]], a[idx[j]])
        denom = np.linalg.norm(np.linalg.solve(K.T, R @ candidates.T)[:2], axis=0)
        check(np.all(denom > 1e-12), "Degenerate sampled rays")
        distances = np.abs(a @ candidates.T) / denom
        best = np.argmin(np.median(distances, axis=0))
        mask = distances[:, best] <= limit
        check(
            mask.sum() >= max(3, 0.7 * len(a)),
            "Insufficient consistent straight-wall samples",
        )
        masks.append(mask)
    sets = [a[m] for a, m in zip(all_sets, masks)]
    normals = []
    for a in sets:
        check(np.linalg.norm(np.ptp(a, axis=0)) > 0.01, "Side baseline too short")
        normals.append(np.linalg.svd(a, full_matrices=False)[2][-1])
    cross = unit(np.cross(*normals))
    tilt = float(np.degrees(np.arcsin(np.clip(abs(cross @ up), 0, 1))))
    axis = unit(cross - (cross @ up) * up)
    transverse = unit(np.cross(up, axis))
    # Refit both planes through the common axis direction, then orient inwards.
    mid = np.mean([a.mean(0) for a in sets], axis=0)
    basis = np.stack([transverse, up])
    N = []
    residual = []
    for a in sets:
        n = np.linalg.svd(a @ basis.T, full_matrices=False)[2][-1] @ basis
        if n @ mid < 0:
            n = -n
        N.append(n)
        line = np.linalg.solve(K.T, R @ n)
        residual.append((a @ n / np.linalg.norm(line[:2])).tolist())
    N = np.array(N)
    check(np.prod(N @ transverse) < 0, "Sides do not straddle axis")
    A = np.c_[N @ transverse, N @ up - 1]
    check(np.linalg.cond(A) < 100, "Unstable contact constraint")
    offset, r = np.linalg.solve(A, H * (N @ up))
    O = transverse * offset + (r - H) * up
    check(
        0 < 2 * r < H and all(np.all(a @ (O - r * n) > 0) for a, n in zip(sets, N)),
        "Impossible cylinder or camera inside height envelope",
    )
    peak = float(max(abs(v) for row in residual for v in row))
    flags = []
    if any(not m.all() for m in masks):
        flags.append("Rejected side samples: inspect overlay")
    if peak > limit:
        flags.append("Side residual exceeds limit")
    if tilt > 3:
        flags.append("Side directions inconsistent with support")
    result = dict(
        diameter_mm=float(2 * r),
        axis_world=axis.tolist(),
        axis_point_mm=(C + O).tolist(),
        support_distance_mm=float(H),
        unconstrained_tilt_deg=tilt,
        side_errors_px=residual,
        peak_px=peak,
        issues=flags,
    )
    result["accepted"] = [m.tolist() for m in masks]
    result["all_side_residuals_px"] = [
        ((a @ n) / np.linalg.norm(np.linalg.solve(K.T, R @ n)[:2])).tolist()
        for a, n in zip(all_sets, N)
    ]
    if ends is not None:
        # Two distinct physical rim planes, identified by tangent support lines.
        stations = []
        for item in ends:
            q = rays(points(item["line"], 2, 2))
            check(
                len(q) == 2 and np.linalg.norm(q[0] - q[1]) > 0.005,
                "Invalid end tangent",
            )
            n = unit(np.cross(*q))
            if n @ mid < 0:
                n = -n
            l = float(n @ axis)
            check(abs(l) > 0.2, "End line nearly parallel to cylinder axis")
            rho = float(item["radius_mm"])
            check(0 <= rho <= r + 1e-7, "End radius must lie within body")
            stations.append(((rho * np.sqrt(max(0, 1 - l * l)) - n @ O) / l, l))
        check(
            len(stations) == 2 and stations[0][1] * stations[1][1] < 0,
            "Need opposite end supports",
        )
        lo, hi = sorted(stations, key=lambda t: -t[1])
        check(lo[0] < hi[0], "Inverted end planes")
        for a, n in zip(sets, N):
            b = O - r * n
            axial = (a @ axis) * (b @ b) / (a @ b)
            check(
                axial.min() >= lo[0] - 1e-5 and axial.max() <= hi[0] + 1e-5,
                "Side samples outside end planes",
            )
        result["length_mm"] = float(hi[0] - lo[0])
    return result


def cylinder(o, out):
    check(
        len(o["views"]) == 1 and o.get("supported") is True,
        "One view of a circular cylinder resting on its straight wall required",
    )
    view = o["views"][0]
    im, K, d, _ = frame(view)
    h, w = im.shape[:2]
    sides = [points(p, 3, 2) for p in o["sides"]]
    check(len(sides) == 2, "Need two sets of silhouette samples")
    ends = o.get("ends")
    for p in sides:
        inside(p, w, h)
    if ends is not None:
        check(len(ends) == 2, "Two end tangents required")
        for t in ends:
            inside(points(t["line"], 2, 2), w, h)
    limit = float(o.get("side_limit_px", 2.0))
    check(0 < limit <= 10, "Invalid fit limit")
    issues = [
        "Check circularity, constant radius, support contact and independent dimensions"
    ]
    cal = {}
    page = im.copy()
    check(
        not any(k in o for k in ("reference", "references", "charuco")),
        "Do not mix calibration models",
    )
    if "sensitivity" in o:
        check(
            K is None and not any(k in o for k in ("anchors", "checks")),
            "Do not mix scenario and camera data",
        )
        from multiscale import multiple, draw

        s = o["sensitivity"]
        _, cal = multiple(im, s["references"])
        draw(page, cal)
        check(all(cal["accepted"]), "Inconsistent ruler marks")
        heights = np.asarray(s["camera_heights_mm"], float)
        check(
            heights.ndim == 1
            and 2 <= len(heights) <= 32
            and np.all(np.diff(heights) > 0)
            and 0 < heights[0] < heights[-1] < 1e6,
            "Use distinct increasing scenario heights",
        )
        offset = float(s["ruler_height_mm"])
        check(0 <= offset < heights[0], "Invalid ruler height")
        rows = []
        for H in heights:
            f = cal["scale_px_per_mm"] * (H - offset)
            k = np.array([[f, 0, (w - 1) / 2], [0, f, (h - 1) / 2], [0, 0, 1]])
            row = solve(
                sides, k, np.zeros(5), np.eye(3), np.array([0.0, 0.0, -H]), ends, limit
            )
            row["assumed_f_px"] = float(f)
            rows.append(row)
        mode = "sensitivity"
        issues.append(
            "Hypothetical perpendicular camera, centred principal point, undistorted pixels. No identified absolute size."
        )
    else:
        check(
            K is not None and "anchors" in o and "checks" in o,
            "Lens and board checks required",
        )
        for name in ("anchors", "checks"):
            pts = points(o[name], 1, 4)
            inside(pts[:, :2], w, h)
            for p in pts:
                cv.drawMarker(
                    page,
                    tuple(np.rint(p[:2]).astype(int)),
                    (20, 180, 245) if name == "anchors" else (245, 30, 210),
                    cv.MARKER_CROSS,
                    15,
                    2,
                )
        board = cv.convexHull(np.array(o["anchors"], dtype="f")[:, :2].copy())
        check(cv.contourArea(board) >= 0.02 * w * h, "Support control area too small")
        if any(
            cv.pointPolygonTest(board, tuple(x), False) < 0
            for side in sides
            for x in side
        ):
            issues.append("Side samples outside anchor hull: verify extrapolation")
        _, cal = metric(o, K, d)
        pose = cal["pose"]
        rows = [
            solve(
                sides,
                K,
                d,
                np.array(pose["R"]),
                np.array(pose["center_mm"]),
                ends,
                limit,
            )
        ]
        mode = "calibrated"
    for row in rows:
        issues.extend(row["issues"])
    for i, p in enumerate(sides):
        mask = np.all([row["accepted"][i] for row in rows], axis=0)
        for x, ok in zip(p, mask):
            cv.circle(
                page,
                tuple(np.rint(x).astype(int)),
                9,
                (240, 245, 0) if ok else (30, 30, 255),
                3,
            )
        if mask.sum() > 1:
            cv.polylines(page, [np.rint(p[mask]).astype("i")], False, (250, 240, 0), 2)
    for t in ends or []:
        cv.line(page, *np.rint(t["line"]).astype("i"), (100, 245, 100), 2)
    page = cv.copyMakeBorder(
        page, 0, 110, 0, max(0, 1100 - w), cv.BORDER_CONSTANT, value=(40, 30, 16)
    )
    msg = (
        "SCENARIOS ONLY - unknown camera height"
        if mode == "sensitivity"
        else "Calibrated support plane - verify contact"
    )
    for j, line in enumerate(
        [
            msg,
            "Conditional diameters (mm): "
            + ", ".join(f"{q['diameter_mm']:.3f}" for q in rows[:5]),
            "Check CSV and side residuals. No correction for taper or non-circularity.",
        ]
    ):
        cv.putText(
            page, line, (20, h + 29 + 34 * j), 0, 0.72, (245, 245, 245), 1, cv.LINE_AA
        )
    path = out / "cylinder.csv"
    with path.open("w", newline="") as f:
        fields = [
            "support_distance_mm",
            "diameter_mm",
            "length_mm",
            "unconstrained_tilt_deg",
            "peak_px",
            "issues",
        ]
        fields = ["mode"] + fields
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(dict(row, mode=mode) for row in rows)
    from hashlib import sha256

    pic = save(out, "map1.png", page)
    return dict(
        status="review",
        mode=mode,
        calibration=cal,
        rows=rows,
        issues=sorted(set(issues)),
        csv=str(path),
        map=pic,
        output_sha256={
            p.name: sha256(p.read_bytes()).hexdigest() for p in (path, Path(pic))
        },
    )
