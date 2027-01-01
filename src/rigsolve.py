"""Pinhole metrology with a rigid 3-D target and unknown, per-view intrinsics."""

import csv
import hashlib
import re

import cv2 as cv
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial import ConvexHull
from scipy.spatial.distance import pdist

from eyes10 import check, inside, points, read, save
from rangefit import hashes, label


def _normalization(x):
    """Translate centroid to zero, set RMS radius to sqrt(d)."""
    center = x.mean(axis=0)
    scale = 1 / np.sqrt(np.mean((x - center) ** 2))
    t = np.eye(x.shape[1] + 1)
    t[:-1] *= scale
    t[:-1, -1] = -scale * center
    return t, (x - center) * scale


def _hom(x):
    return np.c_[x, np.ones(len(x))]


def _project(p, world):
    r = _hom(world) @ p.T
    check(np.all(r[:, 2] > 1e-7), "A point is behind the camera or on the horizon")
    return r[:, :2] / r[:, 2:]


def _camera(X, y, sd):
    # A full pinhole projection has 11 free coefficients. The last coefficient
    # is safe to fix to one *after* translating the origin to the target center.
    sv = np.linalg.svd(X - X.mean(axis=0), compute_uv=False)
    check(
        sv[-1] > 0.05 * sv[0],
        "Flat or thin anchor set. Spread anchors in all three dimensions",
    )
    T, x = _normalization(X)
    U, u = _normalization(y)
    x = _hom(x)
    z = np.zeros_like(x)
    a = np.vstack((np.c_[x, z, -u[:, 0:1] * x], np.c_[z, x, -u[:, 1:2] * x]))
    _, s, vt = np.linalg.svd(a, full_matrices=False)
    check(
        s[-2] > 1e-4 * s[0] and s[-2] > 3 * s[-1] and abs(vt[-1, -1]) > 1e-7,
        "Ambiguous camera. Check tier positions and anchor IDs",
    )
    p0 = vt[-1, :-1] / vt[-1, -1]

    def residual(p):
        r = x @ np.r_[p, 1].reshape(3, 4).T
        return ((r[:, :2] / np.maximum(1e-8, r[:, 2:]) - u) / U[0, 0]).ravel()

    def jac(x, p):
        r = x @ np.r_[p, 1].reshape(3, 4).T
        depth = np.maximum(1e-8, r[:, 2:])
        d = x / depth / U[0, 0]
        j = np.zeros((len(x), 2, 11))
        j[:, 0, :4] = j[:, 1, 4:8] = d
        j[:, :, 8:] = -(r[:, :2] / depth)[:, :, None] * d[:, None, :3]
        return j.reshape(-1, 11)

    fit = least_squares(
        residual,
        p0,
        jac=lambda p: jac(x, p),
        x_scale="jac",
        loss="soft_l1",
        f_scale=2 * sd,
        max_nfev=100,
    )
    check(fit.success, "Camera refinement did not converge")
    p = np.linalg.solve(U, np.r_[fit.x, 1].reshape(3, 4)) @ T
    err = np.linalg.norm(_project(p, X) - y, axis=1)
    check(
        np.linalg.cond(p[:, :3]) < 1e7,
        "Camera is nearly affine. Increase the tier spacing",
    )
    C = np.linalg.solve(p[:, :3], -p[:, 3])
    # First-order pixel sensitivity. Shared anchor perturbations must act on
    # both ends of a dimension through the same camera, not independently.
    j = jac(x, fit.x)
    weights = (1 + (fit.fun / (2 * sd)) ** 2) ** (-0.75)
    inverse = np.linalg.pinv(weights[:, None] * j) * weights[None, :]

    def influence(point):
        return jac(_hom(point[None]) @ T.T, fit.x) @ inverse

    return p, C, err, influence


def _intersect(obs, cams):
    # Initialize from an orthogonal ray fit, then minimize pixel errors.
    rays = []
    rhs = []
    for i, uv in obs.items():
        p, c, _ = cams[i]
        ray = np.linalg.solve(p[:, :3], np.r_[uv, 1.0])
        ray /= np.linalg.norm(ray)
        rays.append(ray)
        rhs.append(c)
    rays = np.array(rays)
    angle = float(np.rad2deg(np.arccos(np.clip(np.min(abs(rays @ rays.T)), 0, 1))))
    if angle < 1:
        return None, angle, None, None
    projectors = np.eye(3) - rays[:, :, None] * rays[:, None, :]
    x = np.linalg.solve(
        projectors.sum(0), (projectors @ np.array(rhs)[:, :, None]).sum(0)[:, 0]
    )
    mats = np.array([cams[i][0] for i in obs])
    uv = np.array(list(obs.values()))

    def pixel(t):
        h = mats @ np.r_[t, 1.0]
        z = np.maximum(h[:, 2:], 1e-7)
        y = h[:, :2] / z
        j = (mats[:, :2, :3] - y[:, :, None] * mats[:, 2:, :3]) / z[:, :, None]
        return (y - uv).ravel(), j.reshape(-1, 3)

    if min(mats[:, 2] @ np.r_[x, 1.0]) <= 1e-7:
        return None, angle, None, None
    fit = least_squares(
        lambda t: pixel(t)[0], x, jac=lambda t: pixel(t)[1], max_nfev=50
    )
    if not fit.success or min(mats[:, 2] @ np.r_[fit.x, 1.0]) <= 1e-7:
        return None, angle, None, None
    err = np.linalg.norm(fit.fun.reshape(-1, 2), axis=1)
    h = np.linalg.pinv(fit.jac)
    sens = {}
    for j, i in enumerate(obs):
        gain = h[:, 2 * j : 2 * j + 2]
        sens[i] = (gain, gain @ cams[i][2](fit.x))
    return fit.x, angle, err, sens


def _span(a, b, xyz, sensitivity, sd):
    delta = xyz[a] - xyz[b]
    length = float(np.linalg.norm(delta))
    check(length > 1e-8, "Coincident length endpoints")
    u = delta / length
    variance = 0.0
    shared = {}
    for name, sign in ((a, 1), (b, -1)):
        for i, (obs, anchors) in sensitivity[name].items():
            variance += np.linalg.norm(u @ obs) ** 2
            shared[i] = shared.get(i, 0) + sign * (u @ anchors)
    variance += sum(v @ v for v in shared.values())
    return {
        "ids": [a, b],
        "mm": length,
        "conditional_sd_mm": float(sd * np.sqrt(variance)),
    }


def _valid(k):
    return isinstance(k, str) and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,31}", k)


def _third_view(cams, target):
    """Suggest views outside the plane of a reliable pair, without assuming visibility."""
    rays = np.asarray([c - target for _, c, _ in cams])
    if len(rays) != 2 or np.min(np.linalg.norm(rays, axis=1)) < 1e-6:
        return None
    a, b = rays / np.linalg.norm(rays, axis=1, keepdims=True)
    if abs(a @ b) > 0.98:
        return None
    middle = (a + b) / np.linalg.norm(a + b)
    normal = np.cross(a, b)
    normal /= np.linalg.norm(normal)
    return {
        "origin_mm": target.tolist(),
        "directions_to_camera": [
            (np.cos(np.pi / 6) * middle + sign * 0.5 * normal).tolist()
            for sign in (-1, 1)
        ],
        "instruction": "If depth needs confirmation, tilt 30 degrees out of the plane of the pair. Choose the side with fewer occlusions.",
    }


def _solve(o):
    views = o["views"]
    check(
        2 <= len(views) <= 10 and o.get("undistorted") is True,
        "Use 2-10 pinhole views. Confirm undistorted input",
    )
    state = views[0].get("state")
    check(
        isinstance(state, str)
        and state.strip()
        and all(v.get("state") == state for v in views),
        "Each view must name the same rigid assembly state",
    )
    sd = float(o.get("sd_px", 0.5))
    limit = float(o.get("limit_px", 2))
    tol = float(o.get("limit_mm", 0.5))
    check(
        0.05 <= sd <= 5 and 0.05 <= limit <= 10 and 0.001 <= tol <= 10,
        "Invalid SD or limits",
    )
    anchors = o["anchors"]
    controls = o["checks"]
    bars = o["bars"]
    lengths = o["lengths"]
    check(
        10 <= len(anchors) <= 250
        and 3 <= len(controls) <= 50
        and 2 <= len(bars) <= 12
        and 1 <= len(lengths) <= 120,
        "Use 10-250 anchors, 3-50 checks, 2-12 bars and 1-120 lengths",
    )
    endpoints = []
    for bar in bars:
        check(
            isinstance(bar["ids"], (list, tuple))
            and len(bar["ids"]) == 2
            and 0 < float(bar["mm"]) <= 1e6,
            "Invalid check bar",
        )
        endpoints.extend(bar["ids"])
    check(
        all(
            isinstance(pair, (list, tuple))
            and len(pair) == 2
            and pair[0] != pair[1]
            and all(_valid(k) for k in pair)
            for pair in lengths
        ),
        "Use distinct pairs for lengths",
    )
    targets = list(dict.fromkeys(k for pair in lengths for k in pair))
    all_ids = [*anchors, *controls, *endpoints, *targets]
    check(
        all(_valid(k) for k in all_ids) and len(set(all_ids)) == len(all_ids),
        "Use distinct IDs for anchors, checks, bars and target tracks",
    )
    X = points(list(anchors.values()), 10, 3)
    W = points(list(controls.values()), 3, 3)
    check(
        np.max(abs(np.vstack([X, W]))) <= 1e6 and pdist(np.vstack([X, W])).min() > 1e-5,
        "Check coordinates must differ from anchors and each other",
    )
    check(
        np.linalg.matrix_rank(W - W.mean(axis=0)) >= 2,
        "Spread check points over more than one line",
    )
    flags = []

    def flag(message):
        if message not in flags:
            flags.append(message)

    poses = []
    cams = []
    tracks = {name: {} for name in [*controls, *endpoints, *targets]}
    for i, v in enumerate(views):
        pts = v["points"]
        check(
            not v.get("camera"),
            "Rig requires already undistorted pixel coordinates. Do not supply a camera file",
        )
        check(set(pts) <= set(all_ids), "Unknown point ID. Check ID spelling")
        uv = points(list(pts.values()), 10, 2)
        check(np.min(pdist(uv)) > 1, "Repeated or unresolved image points")
        fit_ids = [k for k in anchors if k in pts]
        check(len(fit_ids) >= 10, "At least ten distributed fitting anchors per view")
        check_ids = [k for k in controls if k in pts]
        check(len(check_ids) >= 3, "At least three held-out checks per view")
        train = np.array([anchors[k] for k in fit_ids], float)
        p, c, error, influence = _camera(
            train, np.array([pts[k] for k in fit_ids], float), sd
        )
        cams.append((p, c, influence))
        hold = np.array([controls[k] for k in check_ids], float)
        check(
            np.linalg.matrix_rank(hold - hold.mean(axis=0)) >= 2,
            "Each view needs noncollinear checks",
        )
        residuals = _project(p, hold) - np.array([pts[k] for k in check_ids], float)
        check_error = np.linalg.norm(residuals, axis=1)
        poses.append(
            {
                "id": i + 1,
                "projection": p.tolist(),
                "center_mm": c.tolist(),
                "anchor_ids": fit_ids,
                "errors_px": error.tolist(),
                "check_ids": check_ids,
                "checks_px": check_error.tolist(),
                "check_vectors_px": residuals.tolist(),
            }
        )
        if error.max() > limit:
            flag(f"View {i + 1} anchor error exceeds pixel limit")
        if check_error.max() > limit:
            flag(f"View {i + 1} held-out reprojection exceeds pixel limit")
        for k, track in tracks.items():
            if k in pts:
                track[i] = np.asarray(pts[k], float)
    xyz = {}
    sens = {}
    diagnostics = {}
    hull = ConvexHull(X).equations
    for k, obs in tracks.items():
        check(len(obs) >= 2, f"Track {k} needs at least two views")
        x, angle, error, deriv = _intersect(obs, cams)
        row = {"views": [i + 1 for i in obs], "max_acute_angle_deg": angle}
        diagnostics[k] = row
        if angle < 10:
            flag(f"Weak ray intersection for {k}")
        if x is None:
            flag(f"Unresolved track {k}")
            continue
        xyz[k] = x
        sens[k] = deriv
        row["errors_px"] = error.tolist()
        if error.max() > limit:
            flag(f"Track {k} exceeds pixel limit")
        if k in controls:
            err = float(np.linalg.norm(x - np.array(controls[k], float)))
            row["check_error_mm"] = err
            if err > tol:
                flag(f"Check {k} exceeds 3D limit")
        if k in targets and (hull[:, :3] @ x + hull[:, 3]).max() > tol:
            flag(f"Target {k} outside anchor volume")
    direction = []
    witnesses = []
    for bar in bars:
        a, b = bar["ids"]
        if {a, b} <= xyz.keys():
            span = _span(a, b, xyz, sens, sd)
            span["reference_mm"] = float(bar["mm"])
            span["error_mm"] = span["mm"] - span["reference_mm"]
            if abs(span["error_mm"]) > 0.7 * tol:
                flag(f"Independent bar {a}-{b} exceeds 70% of 3D limit")
            witnesses.append(span)
            direction.append((xyz[a] - xyz[b]) / span["mm"])
    if len(direction) == len(bars):
        directions = np.asarray(direction)
        if np.min(abs(directions @ directions.T)) > 0.85:
            flag("Independent bars too parallel")
        # If depth is the weakly observed axis, require an out-of-plane bar.
        _, s, vt = np.linalg.svd(X - X.mean(axis=0), full_matrices=False)
        if s[-1] < 0.6 * s[-2] and np.max(abs(directions @ vt[-1])) < 0.5:
            flag("Independent bars do not check depth")
        vectors = directions * np.array([float(b["mm"]) for b in bars])[:, None]
        if max(float(b["mm"]) for b in bars) < 0.3 * np.max(pdist(X)):
            flag("Independent bars too short for the target span")
        if (
            np.max(abs(vectors @ vt[-1])) < 0.4 * np.ptp(X @ vt[-1])
            and s[-1] < 0.6 * s[-2]
        ):
            flag("Independent bars do not span enough depth")
    dims = []
    for a, b in lengths:
        if {a, b} <= xyz.keys():
            span = _span(a, b, xyz, sens, sd)
            span["layers"] = [
                f"map{i + 1}" for i in sorted(tracks[a].keys() & tracks[b].keys())
            ]
            if not span["layers"]:
                flag(f"No shared view for {a}-{b}")
            if 2 * span["conditional_sd_mm"] > tol:
                flag(f"High sensitivity on {a}-{b}")
            # A fixture may compress in only one axis. Two accurate bars
            # perpendicular to that axis give no evidence for its scale.
            axis = (xyz[a] - xyz[b]) / span["mm"]
            aligned = [
                w
                for w, d in zip(witnesses, direction)
                if abs(axis @ d) >= np.cos(np.pi / 6)
                and w["reference_mm"] >= 0.7 * span["mm"]
            ]
            if not aligned:
                flag(f"No long independent bar in the direction of {a}-{b}")
            else:
                witness = max(aligned, key=lambda w: w["reference_mm"])
                span["check_bar_ids"] = witness["ids"]
                if (
                    abs(witness["error_mm"]) * span["mm"] / witness["reference_mm"]
                    > tol
                ):
                    flag(f"Independent bar scale transfer exceeds limit on {a}-{b}")
            dims.append(span)
    suggestion = _third_view(cams, X.mean(axis=0)) if not flags else None
    if any(s.startswith(("Weak ray", "Unresolved", "High sensitivity")) for s in flags):
        action = "Move sideways for 30-50 degrees of separation and keep the same IDs in focus."
    elif any("direction" in s for s in flags):
        action = "Add an independently measured bar along the requested axis, at least 70% of its span."
    elif any("bar" in s for s in flags):
        action = "Measure tier spacing and print scale again. Add separate long horizontal and vertical checks."
    elif any("outside" in s for s in flags):
        action = (
            "Move reference tiers around the measured region and bracket it in depth."
        )
    elif any("shared view" in s for s in flags):
        action = "Add a rigid view containing both endpoints of each distance."
    elif flags:
        action = "Check ID correspondence, rigidity, lens correction and held-out marks before recapturing."
    else:
        action = "Inspect overlays and verify critical dimensions with a separate physical measurement."
    if suggestion:
        action += " " + suggestion["instruction"]
    return {
        "next_view": suggestion,
        "status": "review" if flags else "checks_passed",
        "issues": flags,
        "next_action": action,
        "scope": "rig_points_only" if not flags else "diagnostics_only",
        "xyz_mm": {} if flags else {k: xyz[k].tolist() for k in targets},
        "dimensions": {"lengths": [] if flags else dims},
        "poses": poses,
        "tracks": diagnostics,
        "bar_checks": witnesses,
        "limits": {
            "limit_px": limit,
            "limit_mm": tol,
            "bar_limit_mm": 0.7 * tol,
            "min_angle_deg": 10,
            "sd_px": sd,
        },
        "assumptions": [
            "Pinhole views, static IDs, known exact anchors, bars measured separately.",
            "Local sensitivity includes shared camera fit noise. It excludes bias, fixture errors and distortion.",
        ],
    }


def _overlay(options, result, out, i, v, pose, im):
    anchors = options["anchors"]
    checks = options["checks"]
    ends = {k for b in options["bars"] for k in b["ids"]}
    ok = result["status"] == "checks_passed"
    pts = v["points"]
    h, w = im.shape[:2]
    inside(np.asarray(list(pts.values()), float), w, h)
    scale = max(0.4, min(1.0, w / 2400))
    pixels = {k: tuple(np.rint(p).astype(int)) for k, p in pts.items()}

    occupied = [(x - 7, y - 7, x + 7, y + 7) for x, y in pixels.values()]

    def text(msg, pos, color, dimension=False):
        (width, height), desc = cv.getTextSize(msg, 0, scale, 1)
        x, y = pos
        if dimension:
            offsets = [
                (-width // 2, height + 13),
                (-width // 2, -18),
                (13, -10),
                (-width - 13, -10),
            ]
        else:
            offsets = [
                (12, -5),
                (-width - 12, -5),
                (12, height + 7),
                (-width - 12, height + 7),
            ]
        for dx, dy in offsets:
            u = int(max(1, min(w - width - 2, x + dx)))
            v = int(max(height + 2, min(h - desc - 2, y + dy)))
            pos = (u, v)
            if all(
                u + width + 3 < a or u - 3 > c or v + desc + 3 < b or v - height - 3 > d
                for a, b, c, d in occupied
            ):
                break
        occupied.append((u, v - height, u + width, v + desc))

        cv.putText(im, msg, pos, 0, scale, (0, 0, 0), 3, cv.LINE_AA)
        cv.putText(im, msg, pos, 0, scale, color, 1, cv.LINE_AA)

    def line(a, b, msg, color):
        if a in pixels and b in pixels:
            cv.line(im, pixels[a], pixels[b], color, 2, cv.LINE_AA)
            text(
                msg,
                tuple(((np.array(pixels[a]) + pixels[b]) // 2).astype(int)),
                color,
                True,
            )

    for b in options["bars"]:
        line(*b["ids"], f"ref {float(b['mm']):g} mm", (255, 170, 45))
    for j, (a, b) in enumerate(options["lengths"]):
        value = f"{result['dimensions']['lengths'][j]['mm']:.3f} mm" if ok else "REVIEW"
        line(a, b, value, (55, 235, 125) if ok else (50, 70, 255))
    for k, (x, y) in pixels.items():
        color = (
            (0, 185, 255)
            if k in anchors
            else (255, 75, 220)
            if k in checks
            else (255, 170, 45)
            if k in ends
            else (60, 245, 175)
        )
        cv.drawMarker(im, (x, y), color, cv.MARKER_CROSS, 12, 2, cv.LINE_AA)
        text(k, (x, y), color)
    for k, delta in zip(pose["check_ids"], pose["check_vectors_px"]):
        q = np.rint(np.array(pts[k], float) + delta)
        if ((q >= 0) & (q < [w, h])).all():
            cv.circle(im, tuple(q.astype(int)), 8, (255, 255, 255), 1, cv.LINE_AA)
    label(
        im,
        f"#{i} {result['status']} | orange anchors, pink checks, blue bars | max check {max(pose['checks_px']):.2f} px",
    )
    pose["map"] = save(out, f"map{i}.png", im)


def rig(options, out):
    """Fit unknown projection matrices, validate independent evidence and draw every view."""
    result = _solve(options)
    seen = set()
    ok = result["status"] == "checks_passed"
    for i, (v, pose) in enumerate(zip(options["views"], result["poses"]), 1):
        im = read(v["path"])
        digest = hashlib.sha256(im).digest()
        check(digest not in seen, "Duplicate image")
        seen.add(digest)
        _overlay(options, result, out, i, v, pose, im)
    with (out / "rig.csv").open("x", newline="", encoding="utf8") as f:
        writer = csv.writer(f)
        writer.writerow(["a", "b", "length_mm", "conditional_sd_mm", "status"])
        for j, (a, b) in enumerate(options["lengths"]):
            row = result["dimensions"]["lengths"][j] if ok else {}
            writer.writerow(
                [a, b, row.get("mm"), row.get("conditional_sd_mm"), result["status"]]
            )
    result["output_sha256"] = hashes(out)
    return result
