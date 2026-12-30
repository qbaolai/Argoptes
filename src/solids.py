"""Sparse multi-view observations of agent-specified polyhedra."""

import hashlib

import cv2 as cv
import numpy as np
from scipy.optimize import least_squares

from eyes10 import check, read, save

# AB is the scale gauge. C of a triangular base can be any non-collinear point.
FIELDS = {
    "box": ["depth", "height"],
    "tri_prism": ["depth", "height", "cx"],
    "tri_pyramid": ["depth", "height", "cx", "apex_x", "apex_y"],
    "pyramid": ["depth", "height", "apex_x", "apex_y"],
    "frustum": ["depth", "height", "top_width", "top_depth", "offset_x", "offset_y"],
}
SIGNED = {"cx", "apex_x", "apex_y", "offset_x", "offset_y"}


def vertices(kind, d):
    w, b, h = d["width"], d["depth"], d["height"]
    rect = np.array([[0, 0, 0], [w, 0, 0], [w, b, 0], [0, b, 0]], float)
    base = rect
    if kind.startswith("tri"):
        base = np.array([[0, 0, 0], [w, 0, 0], [d["cx"], b, 0]], float)
    if kind.endswith("pyramid"):
        top = [[d["apex_x"], d["apex_y"], h]]
    elif kind == "frustum":
        top = rect * [d["top_width"] / w, d["top_depth"] / b, 1] + [
            d["offset_x"],
            d["offset_y"],
            h,
        ]
    else:
        top = base + [0, 0, h]
    ids = "ABCD"[: len(base)] + ("P" if len(top) == 1 else "EFGH"[: len(top)])
    return ids, np.vstack([base, top])


def intersection(lines, w, h):
    check(len(lines) == 2, "Supply two edge traces")
    normals = []
    offsets = []
    traces = []
    for line in lines:
        q = np.asarray(line, float)
        check(
            q.ndim == 2
            and q.shape[1] == 2
            and len(q) >= 2
            and np.all((q >= 0) & (q < [w, h])),
            "Invalid edge samples",
        )
        _, sv, vh = np.linalg.svd(q - q.mean(axis=0), full_matrices=False)
        check(sv[0] > 3 and sv[1] < 0.2 * sv[0], "Poorly defined edge")
        normals.append(vh[1])
        offsets.append(vh[1] @ q.mean(axis=0))
        traces.append((q, vh[0], float(sv[1] / np.sqrt(len(q)))))
    sine = abs(np.linalg.det(normals))
    check(sine > 0.10, "Unstable intersection: nearly parallel edges")
    vertex = np.linalg.solve(normals, offsets)
    extension = []
    for q, axis, _ in traces:
        t = (q - vertex) @ axis
        extension.append(float(max(0, t.min(), -t.max()) / np.ptp(t)))
    return {
        "pixel": vertex.tolist(),
        "angle_deg": float(np.degrees(np.arcsin(min(1, sine)))),
        "extrapolation": extension,
        "line_rms_px": [t[2] for t in traces],
    }


def solid(o, out):
    kind = o["kind"]
    check(kind in FIELDS, "Unknown solid")
    width = float(o.get("width_mm", 1))
    check(np.isfinite(width) and width > 0, "Invalid AB")
    fixed = {k: float(v) for k, v in o.get("fixed_ratios", {}).items()}
    centered = o.get("centered_apex", False)
    check(
        isinstance(centered, bool) and (not centered or kind.endswith("pyramid")),
        "Invalid apex constraint",
    )
    derived = {"apex_x", "apex_y"} if centered else set()
    check(
        set(fixed) <= set(FIELDS[kind]) - derived
        and all(np.isfinite(v) and (k in SIGNED or v > 0) for k, v in fixed.items()),
        "Invalid fixed ratios",
    )
    fields = [k for k in FIELDS[kind] if k not in fixed and k not in derived]
    check(fields, "Keep at least one dimension free")
    seed = o.get("initial_ratios", {})
    check(set(seed) <= set(fields), "Unknown initial ratio")
    check(1 <= len(o["views"]) <= 16, "Supply 1-16 poses")
    sigma = float(o.get("sigma_px", 1))
    check(0.05 <= sigma <= 50, "Invalid pixel noise")
    flags = [
        "Ideal sharp corners, pinhole projection and supplied correspondences assumed. Inspect overlays. Local sensitivity excludes bias and scale error."
    ]
    if fixed or centered:
        flags.append(
            "Fixed ratios and centering are assumptions. Sensitivity covers free parameters only."
        )
    if "width_mm" not in o:
        flags.append("No metric anchor. All dimensions relative to AB.")

    def shape(x):
        d = dict(width=1.0, **fixed, **dict(zip(fields, x[: len(fields)])))
        if centered:
            if kind == "tri_pyramid":
                d.update(apex_x=(1 + d["cx"]) / 3, apex_y=d["depth"] / 3)
            else:
                d.update(apex_x=0.5, apex_y=d["depth"] / 2)
        return d

    start = [float(seed.get(k, 0.5 if k in SIGNED else 0.75)) for k in fields]
    lower = [-30 if k in SIGNED else 0.005 for k in fields]
    upper = [30.0] * len(fields)
    ids, xyz = vertices(kind, shape(start))
    views = []
    seen = set()
    corners = []
    for i, v in enumerate(o["views"], 1):
        im = read(v["path"])
        key = hashlib.sha256(im).digest()
        check(key not in seen, "Duplicate image")
        seen.add(key)
        h, w = im.shape[:2]
        pts = dict(v.get("points", {}))
        derived = {}
        for label, lines in v.get("corners", {}).items():
            check(label not in pts, "Duplicate vertex")
            info = intersection(lines, w, h)
            derived[label] = info
            pts[label] = info["pixel"]
            if (
                max(info["extrapolation"]) > 0.5
                or info["angle_deg"] < 20
                or max(info["line_rms_px"]) > sigma
            ):
                flags.append(f"View {i}: inspect virtual corner {label}")
        corners.append(derived)
        checks = v.get("checks", {})
        check(
            len(pts) >= 4
            and not set(pts) & set(checks)
            and (set(pts) | set(checks)) <= set(ids),
            "Need 4+ distinct fitting vertices and disjoint checks",
        )
        names = list(pts) + list(checks)
        xy = np.asarray([dict(pts, **checks)[k] for k in names], float)
        check(
            xy.shape == (len(names), 2)
            and np.all((xy >= 0) & (xy < [w, h]))
            and len(np.unique(xy, axis=0)) == len(names),
            "Invalid or duplicate pixels",
        )
        n = len(pts)
        ix = [ids.index(k) for k in names]
        obj = xyz[ix[:n]]
        check(
            np.linalg.matrix_rank(obj - obj[0]) == 3,
            "Include a vertex outside the base plane",
        )
        f = float(v.get("f_px", max(w, h)))
        c = np.array(v.get("principal", [w / 2, h / 2]), float)
        check(
            0.15 * max(w, h) < f < 15 * max(w, h)
            and c.shape == (2,)
            and np.all((c >= 0) & (c < [w, h])),
            "Invalid camera",
        )
        auto = "f_px" not in v
        if auto:
            flags.append(
                f"View {i}: estimated focal length, verify principal point and lens."
            )
        K = np.array([[f, 0, c[0]], [0, f, c[1]], [0, 0, 1.0]])
        ok, r, t = cv.solvePnP(obj, xy[:n], K, None, flags=cv.SOLVEPNP_SQPNP)
        check(
            ok and t[2, 0] > 0,
            "Cannot initialize pose. Check IDs, handedness and ratios.",
        )
        j = len(start)
        start.extend([*r.ravel(), *t.ravel()])
        lower.extend([-np.inf] * 5 + [0.001])
        upper.extend([np.inf] * 6)
        if auto:
            start.append(0.0)
            lower.append(np.log(0.15))
            upper.append(np.log(15))
        views.append((j, auto, f, c, n, ix, names, xy))
    check(
        sum(2 * v[4] for v in views) >= len(start),
        "Insufficient observations. Add poses or measured focal lengths.",
    )

    def project(x, points, v):
        j, auto, f, c, _n, ix, _names, _xy = v
        focal = f * np.exp(x[j + 6]) if auto else f
        cam = points @ cv.Rodrigues(x[j : j + 3])[0].T + x[j + 3 : j + 6]
        uv = c + focal * cam[:, :2] / np.maximum(cam[:, 2:], 1e-5)
        return uv[ix], cam[:, 2].min(), focal

    def residual(x):
        points = vertices(kind, shape(x))[1]
        return np.concatenate(
            [(project(x, points, v)[0][: v[4]] - v[-1][: v[4]]).ravel() for v in views]
        )

    fit = least_squares(
        residual,
        start,
        bounds=(lower, upper),
        loss="soft_l1",
        f_scale=sigma,
        x_scale="jac",
        max_nfev=500,
    )
    check(fit.success, "Fit failed to converge")
    x = fit.x
    _u, s, vt = np.linalg.svd(fit.jac, full_matrices=False)
    check(
        s[-1] > s[0] * 1e-9 and not fit.active_mask.any(),
        "Unobservable or boundary solution. Add independent poses or calibrated intrinsics.",
    )
    sd = np.linalg.norm(vt.T / s, axis=1) * sigma
    if np.max(sd[: len(fields)]) > 0.05:
        flags.append("Weak geometry: local parameter sensitivity exceeds 5% of AB")
    if len(views) == 1:
        flags.append("Single pose. Other solutions may exist.")
    if not any(len(v[-1]) > v[4] for v in views):
        flags.append("No independent check pixels")
    points = vertices(kind, shape(x))[1]
    reports = []
    for i, v in enumerate(views, 1):
        j, auto, f, c, n, ix, names, xy = v
        uv, z, focal = project(x, points, v)
        check(z > 0, "Invalid depth")
        errors = np.linalg.norm(uv - xy, axis=1)
        if errors.max() > 3 * sigma:
            flags.append(f"View {i}: large pixel residual")
        im = read(o["views"][i - 1]["path"])
        for k, (name, a, b) in enumerate(zip(names, xy, uv)):
            pos = tuple(np.round(a).astype(int))
            cv.circle(im, pos, 6, (0, 255, 255) if k < n else (255, 200, 0), 2)
            cv.putText(im, name, pos, 0, 0.7, (0, 0, 255), 2)
            cv.drawMarker(
                im,
                tuple(np.clip(b, -1e6, 1e6).astype(int)),
                (0, 255, 0),
                cv.MARKER_CROSS,
                18,
                2,
            )
        reports.append(
            {
                "f_px": focal,
                "virtual_corners": corners[i - 1],
                "projected": dict(zip(names, uv.tolist())),
                "rvec": x[j : j + 3].tolist(),
                "translation_AB": x[j + 3 : j + 6].tolist(),
                "rms_px": float(np.sqrt(np.mean(errors[:n] ** 2))),
                "fitted_px": dict(zip(names[:n], errors[:n].tolist())),
                "checks_px": dict(zip(names[n:], errors[n:].tolist())),
                "map": save(out, f"map{i}.png", im),
            }
        )
    edges = {
        a + b: float(np.linalg.norm(points[i] - points[j]) * width)
        for i, a in enumerate(ids)
        for j, b in enumerate(ids)
        if j > i
    }
    return {
        "status": "review",
        "units": "mm" if "width_mm" in o else "AB",
        "fixed_ratios": fixed,
        "centered_apex": centered,
        "free_parameters": fields,
        "dimensions": {k: float(val * width) for k, val in shape(x).items()},
        "distances": edges,
        "local_sd": dict(zip(fields, (width * sd[: len(fields)]).tolist())),
        "condition": float(s[0] / s[-1]),
        "views": reports,
        "issues": flags,
    }
