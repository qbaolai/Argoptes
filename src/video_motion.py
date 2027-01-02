"""Relative in-plane motion evidence for one product, without CAD/joint decisions."""

import math

import cv2 as cv
import numpy as np


def _roi_mask(shape, roi):
    mask = np.zeros(shape, np.uint8)
    h, w = shape
    x, y, X, Y = map(float, roi)
    if not (0 <= x < X <= 1 and 0 <= y < Y <= 1):
        raise ValueError("Motion ROIs need normalized [left,top,right,bottom]")
    mask[round(y * h) : round(Y * h), round(x * w) : round(X * w)] = 255
    return mask


def _product(sample):
    image = sample["image"]
    mask = np.zeros(image.shape[:2], np.uint8)
    poly = sample.get("polygon")
    if poly is not None and len(poly) >= 3:
        cv.fillPoly(mask, [np.asarray(poly, np.int32)], 255)
    else:
        x, y, w, h = map(int, sample["bbox"])
        cv.rectangle(mask, (x, y), (x + w - 1, y + h - 1), 255, -1)
    return mask


def _features(gray, mask, n):
    pts = cv.goodFeaturesToTrack(gray, n, 0.012, 5, mask=mask, blockSize=5)
    return np.empty((0, 2), np.float32) if pts is None else pts.reshape(-1, 2)


def _gray(image):
    return image if image.ndim == 2 else cv.cvtColor(image, cv.COLOR_BGR2GRAY)


def _track(samples, options):
    """Sparse chains from a common reference. A broken chain stays broken."""
    prev = _gray(samples[0]["image"])
    mask = _product(samples[0])
    if "base_roi" in options or "moving_roi" in options:
        if not all(k in options for k in ("base_roi", "moving_roi")):
            raise ValueError("Provide both base_roi and moving_roi")
        a, b = [_roi_mask(prev.shape, options[k]) for k in ("base_roi", "moving_roi")]
        if np.any(a & b):
            raise ValueError("Anchor regions must identify two disjoint parts")
        base = _features(prev, a & mask, 120)
        pts = np.vstack((base, _features(prev, b & mask, 120)))
        split = len(base)
    else:
        pts = _features(prev, cv.erode(mask, np.ones((5, 5), np.uint8)), 300)
        split = None
    tracks = np.full((len(samples), len(pts), 2), np.nan, dtype=np.float32)
    tracks[0] = pts
    ids = np.arange(len(pts))
    # Smaller first pass where alignment can be refined by a verified plane warp.
    width = 13 if all(s.get("H") is not None for s in samples) else 19
    params = {"winSize": (width, width), "maxLevel": 3}
    for t, sample in enumerate(samples[1:], 1):
        if len(ids) < 6:
            break
        gray = _gray(sample["image"])
        if gray.shape != prev.shape:
            break
        p = tracks[t - 1, ids]
        q, valid, err = cv.calcOpticalFlowPyrLK(prev, gray, p, None, **params)
        back, valid2, _ = cv.calcOpticalFlowPyrLK(gray, prev, q, None, **params)
        close = np.linalg.norm(back - p, axis=1) < 1.4
        keep = (valid.ravel() == 1) & (valid2.ravel() == 1) & (err.ravel() < 32) & close
        inside = cv.dilate(_product(sample), np.ones((7, 7), np.uint8))
        ix = np.flatnonzero(keep)
        x, y = np.rint(q[ix]).astype(int).T
        h, w = gray.shape
        keep[ix] &= (
            (x >= 0)
            & (x < w)
            & (y >= 0)
            & (y < h)
            & (inside[y.clip(0, h - 1), x.clip(0, w - 1)] > 0)
        )
        ids = ids[keep]
        tracks[t, ids] = q[keep]
        prev = gray
    return tracks.astype(float), split


def _map(points, H):
    h = points @ H[:2, :2].T + H[:2, 2]
    z = points @ H[2, :2] + H[2, 2]
    return h / z[..., None]


def _supported(sample, pixels):
    """Check the footprint of actual calibration controls in this decoded frame."""
    hull = np.asarray(sample.get("hull_px"), dtype=np.float32)
    if (
        hull.ndim != 2
        or hull.shape[1] != 2
        or len(hull) < 3
        or not np.isfinite(hull).all()
        or not cv.isContourConvex(hull)
        or cv.contourArea(hull) <= 1
        or not np.isfinite(pixels).all()
    ):
        return False
    h, w = sample["image"].shape[:2]
    return bool(
        ((hull >= 0) & (hull < [w, h])).all()
        and all(cv.pointPolygonTest(hull, tuple(p), False) >= 0 for p in pixels)
    )


def _space(samples, tracks, warnings):
    """Normalize plane coordinates to reference-pixel noise units for robust fits."""
    matrices = [s.get("H") for s in samples]
    if any(h is not None for h in matrices):
        try:
            H = np.asarray(matrices, dtype=float).reshape(-1, 3, 3)
            if len(H) != len(samples) or not np.isfinite(H).all():
                raise ValueError()
            if np.max(np.linalg.cond(H)) > 1e10:
                raise ValueError()
            with np.errstate(divide="raise", invalid="raise", over="raise"):
                projected = []
                scales = []
                for sample, p, h in zip(samples, tracks, H):
                    q = p[np.isfinite(p[:, 0])]
                    if not _supported(sample, q):
                        warnings.append(
                            "Missing reference hull or tracked points outside calibrated support."
                        )
                        return tracks, 1.0, None
                    if not len(q):
                        projected.append(p)
                        continue
                    z = q @ h[2, :2] + h[2, 2]
                    if z.min() * z.max() <= 0:
                        raise ValueError()
                    w = _map(q, h)
                    sx = np.linalg.norm(_map(q + [1.0, 0.0], h) - w, axis=1)
                    sy = np.linalg.norm(_map(q + [0.0, 1.0], h) - w, axis=1)
                    scales.extend(np.r_[sx, sy])
                    projected.append(_map(p, h))
                if not scales or max(scales) > 5 * min(scales) or min(scales) < 1e-8:
                    raise ValueError()
                factor = float(np.median(scales))
                return np.asarray(projected) / factor, factor, H
        except (ValueError, TypeError, FloatingPointError, np.linalg.LinAlgError):
            warnings.append("Incomplete or unsafe plane transforms. Using image space.")
    warnings.append(
        "Projected 2D motion only. Perspective and depth changes can mimic joints."
    )
    return tracks, 1.0, None


def _pose(p, q, threshold=2.0):
    """Similarity from reference to one frame, with an inlier mask in original indices."""
    good = np.isfinite(q[:, 0])
    ids = np.flatnonzero(good)
    if len(ids) < 4:
        return None
    A, inliers = cv.estimateAffinePartial2D(
        p[ids], q[ids], method=cv.RANSAC, ransacReprojThreshold=threshold, maxIters=300
    )
    if A is None or not np.isfinite(A).all():
        return None
    support = ids[inliers.ravel() > 0]
    if len(support) < 4 or np.linalg.norm(np.ptp(p[support], axis=0)) < 10:
        return None
    if not 0.4 < np.linalg.norm(A[:, 0]) < 2.5:
        return None
    return np.vstack((A, [0, 0, 1])), support


def _apply(M, p):
    return p @ M[:2, :2].T + M[:2, 2]


def _groups(tracks, split, cut):
    """Search training frames for a separated second rigid consensus."""
    start = tracks[0]
    ids = np.arange(len(start))
    if split is not None:
        return ids[:split], ids[split:]
    best_score = 0.0
    groups = (ids, None)
    for q in tracks[1:cut]:
        pose = _pose(start, q)
        if pose is None:
            continue
        A, b = pose
        delta = np.linalg.norm(_apply(A, start) - q, axis=1)
        rest = ids[delta > 3.0]
        second = _pose(start[rest], q[rest])
        if second is None:
            continue
        m = rest[second[1]]
        if min(len(b), len(m)) < max(5, 0.045 * len(ids)):
            continue
        score = min(len(b), len(m)) * np.sqrt(min(60, float(np.median(delta[m]))))
        if score > best_score:
            best_score = score
            groups = (b, m)
    return groups


def _strain(p, q):
    """Flag coherent non-rigidity, never infer flexibility or a material property."""
    valid = np.isfinite(q[:, 0])
    if valid.sum() < 9:
        return 0.0
    p, q = p[valid], q[valid]
    A, support = cv.estimateAffine2D(p, q, ransacReprojThreshold=1.6)
    if A is None or np.mean(support) < 0.8 or not np.isfinite(A).all():
        return 0.0
    span = np.linalg.svd(p - p.mean(0), compute_uv=False) / np.sqrt(len(p))
    if min(span) < 6:
        return 0.0
    s = np.linalg.svd(A[:, :2], compute_uv=False)
    if s[1] < 0.5 or s[0] > 2:
        return 0.0
    return float(s[0] / s[1] - 1)


def _refine(pose, p, reference, current, H0, Ht):
    """Re-align reference patches after removing the coarse pose to reduce LK rotation drift."""
    M, ids = pose
    source = _map(p[ids], np.linalg.inv(H0))
    if not np.isfinite(source).all():
        return pose
    h, w = reference.shape
    x, y = np.maximum(0, np.floor(source.min(axis=0)).astype(int) - 12)
    X, Y = np.minimum([w, h], np.ceil(source.max(axis=0)).astype(int) + 13)
    if X - x < 16 or Y - y < 16:
        return pose
    local = np.array([[1, 0, x], [0, 1, y], [0, 0, 1]], float)
    transform = np.linalg.solve(Ht, M @ H0 @ local)
    aligned = cv.warpPerspective(
        current,
        transform,
        (int(X - x), int(Y - y)),
        flags=cv.INTER_LINEAR | cv.WARP_INVERSE_MAP,
    )
    origin = (source - [x, y]).astype(np.float32)
    target, valid, err = cv.calcOpticalFlowPyrLK(
        reference[y:Y, x:X], aligned, origin, None, winSize=(11, 11), maxLevel=0
    )
    ok = (
        (valid.ravel() == 1)
        & (err.ravel() < 25)
        & (np.linalg.norm(target - origin, axis=1) < 3.5)
    )
    if ok.sum() < max(5, len(ids) * 0.55):
        return pose
    keep = ids[ok]
    dest = _map(target[ok], M @ H0 @ local)
    corrected = _pose(p[keep], dest, threshold=1.0)
    if corrected is None or len(corrected[1]) < 0.7 * len(keep):
        return pose
    return corrected[0], keep[corrected[1]]


def _motion_rows(tracks, groups, H, factor, samples, base_poses):
    b, m = groups
    start = tracks[0]
    if len(b) < 5 or (m is not None and len(m) < 5):
        return []
    parent = start[b].mean(0)
    center = None if m is None else start[m].mean(0)
    rows = []
    if m is not None:
        norm_H = (
            np.diag([1 / factor, 1 / factor, 1]) @ H
            if H is not None
            else np.broadcast_to(np.eye(3), (len(samples), 3, 3))
        )
        reference = _gray(samples[0]["image"])
    for t, q in enumerate(tracks):
        pose = _pose(start[b], q[b])
        if pose is None:
            continue
        if t and m is not None:
            current = _gray(samples[t]["image"])
            pose = _refine(pose, start[b], reference, current, norm_H[0], norm_H[t])
        A, support = pose
        bs = float(np.linalg.norm(A[:, 0]))
        if len(support) < 0.45 * len(b) or (H is not None and abs(bs - 1) > 0.04):
            continue
        # Accept only a well-covered single consensus. One still patch is insufficient.
        if m is None and (
            len(support) < 0.72 * len(b)
            or len(support) < 0.9 * np.isfinite(q[b, 0]).sum()
        ):
            continue

        def xy(pt, index=t):
            if H is not None:
                pt = _map(pt * factor, np.linalg.inv(H[index]))
            if not np.isfinite(pt).all():
                return None
            return np.round(pt, 2).tolist()

        obs = {"base_xy": xy(_apply(A, parent)), "base_inliers": len(support)}
        base_poses[t] = A
        if m is None:
            rows.append((t, obs, None))
            continue
        alt = _pose(start[m], q[m])
        if alt is None or len(alt[1]) < 0.42 * len(m):
            continue
        if t:
            alt = _refine(alt, start[m], reference, current, norm_H[0], norm_H[t])
        B, child_support = alt
        rel = np.linalg.solve(A, B)
        scale = float(np.linalg.norm(rel[:2, 0]))
        d = _apply(rel, center) - center
        angle = math.atan2(rel[1, 0], rel[0, 0])
        obs.update(
            moving_inliers=len(child_support),
            moving_xy=xy(_apply(B, center)),
            predicted_xy=xy(_apply(A, center)),
            relative_scale=round(scale, 5),
            relative_angle_deg=round(math.degrees(angle), 4),
        )
        rows.append((t, obs, (d, angle, scale, _strain(start[m], q[m]))))
    return rows


def _model(rows, cut, center, factor, metric, warnings):
    """Select a kinematic hypothesis on a prefix and check transverse errors on the suffix."""
    train = np.array([i < cut for i, _, _ in rows])
    test = ~train
    unit = "mm" if metric else "px"
    desc = {
        "reference": "first_sample",
        "fit_frames": int(train.sum()),
        "check_frames": int(test.sum()),
        "physical_limits": None,
        "estimate_only": True,
        "independent_physical_validation": False,
    }
    if center is None:
        return dict(desc, type="fixed", unit=None), None
    d, theta, scale, strain = map(np.asarray, zip(*(v for _, _, v in rows)))
    degrees = np.rad2deg(theta)
    amplitude = np.linalg.norm(d, axis=1)
    extent = np.max(amplitude[train])
    max_angle = np.max(np.abs(degrees[train]))
    train_scale = np.max(np.abs(scale[train] - 1))
    # A change in the shape of the moving group is only diagnostic in a verified plane.
    if metric and (strain[train] > 0.07).sum() >= 2 and (strain[test] > 0.07).any():
        warnings.append(
            "Possible shape change. Check tracking, flex, out-of-plane motion and mixed links."
        )
        return dict(
            desc,
            type="possible_flex",
            unit=None,
            max_affine_anisotropy=round(float(np.max(strain)), 4),
        ), None
    if metric and np.max(np.abs(scale - 1)) > 0.045:
        warnings.append("Part scale inconsistent with the supplied plane.")
        return None, None
    if extent < 2 and max_angle < 2.5 and train_scale < 0.04:
        if (
            max(amplitude) < 2.5
            and max(abs(degrees)) < 3
            and max(abs(scale - 1)) < 0.04
        ):
            return dict(desc, type="fixed", unit=None), None
        return None, None
    if max_angle >= 6:
        # For pivot p and moving center c, displacement=(I-R)(p-c).
        M = np.eye(2)[None, :, :] - np.stack(
            (np.cos(theta), -np.sin(theta), np.sin(theta), np.cos(theta)), axis=1
        ).reshape(-1, 2, 2)
        axis, _, _, _ = np.linalg.lstsq(
            M[train].reshape(-1, 2), d[train].ravel(), rcond=None
        )
        residual = np.linalg.norm(d - M @ axis, axis=1)
        if (
            np.max(abs(scale - 1)) > 0.1
            or np.count_nonzero(abs(degrees[train]) > 4) < 2
        ):
            return None, None
        desc.update(
            type="rotation",
            unit="deg",
            pivot_xy=np.round((center + axis) * factor, 5).tolist(),
            pivot_unit=unit,
            period_deg=360,
        )
        warnings.append(
            "Wrapped relative rotation. Occlusion or symmetry can hide whole turns."
        )
        values = degrees
    elif max_angle <= 3 and extent >= 4:
        _, _, vt = np.linalg.svd(d[train], full_matrices=False)
        axis = vt[0]
        if d[train][np.argmax(amplitude[train])] @ axis < 0:
            axis = -axis
        residual = np.linalg.norm(d - (d @ axis)[:, None] * axis, axis=1)
        if np.max(abs(degrees[test])) > 4.5:
            return None, None
        if np.max(abs(scale - 1)) > 0.05:
            warnings.append(
                "Scale varies across parts. A depth change can appear as a projected slide."
            )
            if max(abs(degrees)) < 2 and min(scale) > 0.5 and max(scale) < 2:
                # For a fronto-parallel face in straight translation from a fixed view,
                # 1/k = Z/Z0 and (u-u0)/k is linear in the unobserved displacement.
                desc["perspective_assumption"] = (
                    "Fixed view and fronto-parallel face in pure translation"
                )
                for (_, obs, _), v, k in zip(rows, d @ axis, scale):
                    obs["depth_ratio_if_frontal"] = round(float(1 / k), 6)
                    obs["adjusted_px_if_frontal"] = round(float(v / k), 5)
        desc.update(type="slide", unit=unit, direction_xy=axis.round(7).tolist())
        values = (d @ axis) * factor
    else:
        return None, None
    # A narrow arc can fit either model. Never promote candidates to physical joints.
    bound = max(1.75, 0.12 * extent)
    if (
        np.percentile(residual[train], 95) > bound
        or np.percentile(residual[test], 95) > bound
    ):
        warnings.append(
            "Motion failed a consistency check against a single in-plane joint."
        )
        return None, None
    desc.update(
        fit_p95=round(float(np.percentile(residual[train], 95)) * factor, 5),
        check_p95=round(float(np.percentile(residual[test], 95)) * factor, 5),
        peak_residual=float(residual.max()) * factor,
        residual_unit=unit,
        observed_range=[round(float(f(values)), 5) for f in (min, max)],
    )
    if desc["type"] == "slide":
        desc.update(observed_span=round(float(np.ptp(values)), 5))
    return desc, values


def _trajectory_supported(samples, rows, poses, constraint, H, factor):
    """Check inferred points as well as tracked features after pose refinement."""
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        for i, obs, _ in rows:
            points = [
                obs[key]
                for key in ("base_xy", "moving_xy", "predicted_xy")
                if key in obs
            ]
            if any(p is None for p in points):
                return False
            if constraint["type"] == "rotation":
                pivot = np.asarray(constraint["pivot_xy"]) / factor
                current = _apply(poses[i], pivot) * factor
                points.append(_map(current, np.linalg.inv(H[i])))
            if not _supported(samples[i], np.asarray(points, float)):
                return False
    return True


def _ellipse_phase(path, fit):
    """Fit a conic through the reference origin, then whiten it to a circle."""
    delta = path - path[0]
    span = np.linalg.norm(delta[fit], axis=1).max()
    if span < 30:
        return None
    x, y = (delta / span).T
    system = np.column_stack((x * x, 2 * x * y, y * y, x, y))
    _, sv, basis = np.linalg.svd(system[fit], full_matrices=False)
    if sv[-2] < 1e-5 or sv[-2] < 4 * sv[-1]:
        return None
    a, b, c, u, v = basis[-1]
    Q = np.array([[a, b], [b, c]])
    if np.linalg.det(Q) < 1e-6 or np.linalg.cond(Q) > 30:
        return None
    center = -0.5 * np.linalg.solve(Q, [u, v])
    eigen, rotation = np.linalg.eigh(Q * np.sign(a))
    W = (rotation * np.sqrt(eigen)) @ rotation.T
    unit = (np.column_stack((x, y)) - center) @ W
    angle = np.unwrap(np.arctan2(unit[:, 1], unit[:, 0]))
    return angle - angle[0]


def _projected_arc(tracks, result):
    """Independent image-space model for a stationary base and oblique rotation.

    Under affine projection, every track on a fixed-axis rigid rotor satisfies
    p(t)-p(0)=a*(cos(theta)-1)+b*sin(theta). Fit phase on the changing centroid
    and check that the same phase explains individual tracks on unseen frames.
    """
    n = len(tracks)
    if n < 48:
        return False
    cut = n // 2 + 1
    ids = np.arange(n)
    fit = (ids < cut) & (ids % 4 != 3)
    complete = tracks[:, np.isfinite(tracks[cut - 1, :, 0])]
    if complete.shape[1] < 24:
        return False
    radius = np.linalg.norm(complete[fit] - complete[0], axis=2).max(0)
    stationary = complete[:, radius <= 1.5]
    if stationary.shape[1] < 12 or np.min(np.ptp(stationary[0], axis=0)) < 32:
        return False
    base_error = np.linalg.norm(stationary - stationary[0], axis=2)
    if np.min(np.mean(base_error <= 1.5, axis=1)) < 0.8:
        return False
    active = complete[:, radius > max(24, 0.4 * np.percentile(radius, 96))]
    if active.shape[1] < 12:
        return False
    # Choose the largest coherent set on the training prefix only.
    motion = (active[fit] - active[0]).transpose(1, 0, 2).reshape(active.shape[1], -1)
    motion /= np.linalg.norm(motion, axis=1)[:, None]
    neighbors = (motion @ motion.T) > 0.995
    keep = neighbors[np.argmax(neighbors.sum(axis=1))]
    if keep.sum() < max(12, 0.6 * len(keep)):
        return False
    points = active[:, keep]
    observed = np.isfinite(points[:, :, 0]).all(1)
    if observed.mean() < 0.8 or observed[cut:].mean() < 0.6:
        return False
    # Never fill gaps. LK chains only lose members, so this is a prefix.
    points = points[observed]
    fit = fit[observed]
    displacement = points - points[0]
    path = points.mean(1)
    if np.linalg.norm(np.ptp(points[0], axis=0)) < 24:
        return False
    # Reject a curved translation of an otherwise unchanged patch.
    spread = np.linalg.norm(
        displacement[fit] - displacement[fit].mean(1, keepdims=True), axis=2
    )
    if np.median(spread.max(0)) < 3:
        return False
    phase = _ellipse_phase(path, fit)
    if phase is None:
        return False
    angle = np.rad2deg(phase)
    sweep = np.ptp(angle[fit])
    if not 50 <= sweep <= 180 or np.max(abs(np.diff(angle))) > 15:
        return False
    bins = np.floor(10 * (angle - angle[fit].min()) / sweep)
    if len(np.unique(bins[fit])) < 8 or len(np.unique(bins[~fit])) < 5:
        return False
    # Two disjoint feature subsets must independently support the phase.
    disagreement = 0.0
    for j in (0, 1):
        other = _ellipse_phase(points[:, j::2].mean(1), fit)
        if other is None:
            return False
        disagreement = max(disagreement, float(np.max(abs(np.rad2deg(other) - angle))))
    if disagreement > min(10, 0.12 * sweep):
        return False
    harmonics = np.column_stack((np.cos(phase) - 1, np.sin(phase)))
    coefficients = np.linalg.lstsq(
        harmonics[fit], displacement[fit].reshape(fit.sum(), -1), rcond=None
    )[0]
    residual = np.linalg.norm(
        (harmonics @ coefficients).reshape(points.shape) - displacement, axis=2
    )
    train, check = (float(np.percentile(residual[f], 95)) for f in (fit, ~fit))
    if max(train, check) > 1.75 or residual.max() > 5:
        return False
    model = {
        "type": "rotation",
        "model": "projected_ellipse_phase",
        "unit": "deg",
        "reference": "first_sample",
        "perspective_assumption": "Stationary camera and base, fixed-axis rotation, weak perspective",
        "fit_frames": int(fit.sum()),
        "check_frames": int((~fit).sum()),
        "fit_p95": round(train, 5),
        "check_p95": round(check, 5),
        "residual_unit": "px",
        "peak_residual": float(residual.max()),
        "period_deg": 360,
        "physical_limits": None,
        "estimate_only": True,
        "independent_physical_validation": False,
        "phase_disagreement_deg": round(disagreement, 4),
        "observed_range": [round(float(x), 5) for x in (angle.min(), angle.max())],
    }
    for i, state in enumerate(result["states"]):
        if observed[i]:
            state.update(
                observed=True,
                partition="fit" if fit[i] else "check",
                value=round(float(angle[i]), 5),
                moving_xy=path[i].round(2).tolist(),
                predicted_xy=path[0].round(2).tolist(),
                base_xy=stationary[0].mean(0).round(2).tolist(),
                base_inliers=int((base_error[i] <= 1.5).sum()),
                moving_inliers=int(keep.sum()),
            )
        else:
            state.update(
                observed=False,
                value=None,
                base_xy=None,
                moving_xy=None,
                predicted_xy=None,
            )
    result.update(
        status="candidate",
        constraints=[model],
        observed_frames=int(observed.sum()),
        split_frame=int(result["states"][cut]["frame"]),
        partition="prefix_minus_every_fourth",
    )
    result["warnings"].append(
        "Estimated ellipse phase only. Camera motion, perspective or another curved path can bias this angle. No 3D axis recovered."
    )
    return True


def _continuous_input(samples, options):
    """One coordinate system, one detection per frame, no manual re-anchoring."""
    if not 33 <= len(samples) <= 160 or any(
        key in options for key in ("base_roi", "moving_roi")
    ):
        return False
    shape = samples[0]["image"].shape[:2]
    metric = samples[0].get("H") is not None
    for i, row in enumerate(samples):
        if (
            row.get("hand_near")
            or row.get("clipped")
            or (row.get("H") is not None) != metric
            or row["image"].shape[:2] != shape
        ):
            return False
        if i and (
            row["frame"] != samples[i - 1]["frame"] + 1
            or not 0 < row["time_s"] - samples[i - 1]["time_s"] <= 0.35
        ):
            return False
    return True


def _reversals(values, threshold):
    """Require sustained excursion on both sides of each reported extremum."""
    direction = 0
    peak = 0
    for i, value in enumerate(values):
        delta = value - values[peak]
        if not direction:
            if abs(delta) >= threshold:
                direction = np.sign(delta)
                peak = i
        elif direction * delta > 0:
            peak = i
        elif direction * delta <= -threshold:
            yield peak
            direction *= -1
            peak = i


def _continuous_model(samples, tracks, groups, rows, cut, factor, model, values):
    """Extra checks before combining evidence across short-window boundaries."""
    if model["type"] not in ("slide", "rotation") or values is None:
        return False
    base = groups[0]
    angle = model["type"] == "rotation"
    floor = 4.0 if angle else 2 * factor
    span = float(np.ptp(values))
    # A stationary suffix does not exercise a held-out direction or pivot.
    if np.ptp(values[cut:]) < max(floor, 0.12 * span):
        return False
    if np.max(abs(np.diff(values))) > (15 if angle else max(8 * factor, 0.25 * span)):
        return False
    if model["peak_residual"] > 1.75 * factor:
        return False
    for i, obs, (_, _, scale, strain) in rows:
        if (
            obs["moving_inliers"] < 6
            or obs["base_inliers"] < 6
            or abs(scale - 1) > 0.045
            or strain > 0.07
            or _strain(tracks[0, base], tracks[i, base]) > 0.07
        ):
            return False
    threshold = max(floor, 0.1 * span)
    model.update(
        baseline_frame=int(samples[0]["frame"]),
        observed_span=round(span, 5),
        reversal_frames=[
            int(samples[i]["frame"]) for i in _reversals(values, threshold)
        ],
        reversal_threshold=round(threshold, 5),
        end_offset=round(float(values[-1] - values[0]), 5),
    )
    return True


def analyze_motion(samples, options=None):
    """Report the dominant relative motion for a single uninterrupted product take.

    Optional disjoint normalized base_roi and moving_roi anchor the first image.
    H and hull_px, when supplied, must cover both visible parts in the same plane.
    Residual checks concern model consistency only. All reported motion is estimated.
    """
    options = options or {}
    limit = float(options.get("limit_mm", 0.2))
    if not 0.001 <= limit <= 10:
        raise ValueError("Motion limit_mm must be in [0.001,10]")
    limit = min(limit, 0.2)
    states = [
        {
            "frame": int(s["frame"]),
            "time_s": float(s["time_s"]),
            "observed": False,
            "value": None,
            "base_xy": None,
            "moving_xy": None,
            "predicted_xy": None,
        }
        for s in samples
    ]
    warnings = []
    result = {
        "status": "insufficient",
        "scope": "image_2d",
        "warnings": warnings,
        "constraints": [],
        "states": states,
    }
    n = len(samples)
    if n < 6:
        warnings.append(
            "Need at least six ordered samples for a motion fit with a check interval."
        )
        return result
    continuous = options.get("continuous_only") and not options.get(
        "projected_arc_only"
    )
    if continuous and not _continuous_input(samples, options):
        warnings.append(
            "Needs 33–160 contiguous, unobstructed automatic samples under a single calibration policy."
        )
        return result
    tracks, split = _track(samples, options)
    result.update(
        anchors="automatic" if split is None else "manual", features=tracks.shape[1]
    )
    if tracks.shape[1] < 10:
        warnings.append("Insufficient textured features inside the product.")
        return result
    allow_arc = (
        not continuous and split is None and all(s.get("H") is None for s in samples)
    )
    if options.get("projected_arc_only"):
        if not allow_arc or not _projected_arc(tracks, result):
            warnings.append(
                "Insufficient evidence for projected rotation about a stationary base."
            )
        else:
            warnings.append(
                "Automatic groups may include the background. Inspect both patches."
            )
            if result["observed_frames"] < n:
                warnings.append(
                    "Some samples lack tracking support. No values interpolated."
                )
        return result
    tracks, factor, H = _space(samples, tracks, warnings)
    if continuous and samples[0].get("H") is not None and H is None:
        warnings.append(
            "Continuous measurement requires valid calibration support throughout."
        )
        return result
    if H is not None:
        result["scope"] = "plane_motion_estimate"
    if split is None:
        warnings.append(
            "Automatic groups may contain hands or background. Verify both patches."
        )
    cut = n // 2 + 1
    groups = _groups(tracks, split, cut)
    poses = {}
    rows = _motion_rows(tracks, groups, H, factor, samples, poses)
    result.update(split_frame=int(samples[cut]["frame"]), observed_frames=len(rows))
    insufficient = (
        not rows
        or rows[0][0] != 0
        or len(rows) < 0.8 * n
        or sum(i < cut for i, _, _ in rows) < 4
        or sum(i >= cut for i, _, _ in rows) < max(2, 0.6 * (n - cut))
    )
    if insufficient and allow_arc and _projected_arc(tracks, result):
        if result["observed_frames"] < n:
            warnings.append(
                "Some samples lack tracking support. No values interpolated."
            )
        return result
    for i, obs, _ in rows:
        states[i].update(obs, observed=True, partition="fit" if i < cut else "check")
    if len(rows) < n:
        warnings.append("Some samples lack tracking support. No values interpolated.")
    if insufficient or (continuous and len(rows) != n):
        warnings.append(
            "Track support or check interval too short. Choose two distinct textured regions."
        )
        return result
    center = None if groups[1] is None else tracks[0, groups[1]].mean(0)
    constraint, values = _model(rows, cut, center, factor, H is not None, warnings)
    if constraint is None:
        warnings.append(
            "Motion ambiguous. Try a longer stroke, clearer view or separate part anchors."
        )
        return result
    if H is not None:
        unsafe = None
        if constraint.get("peak_residual", 0) > limit:
            unsafe = "Motion residual exceeds the metric limit."
        elif not _trajectory_supported(samples, rows, poses, constraint, H, factor):
            unsafe = "Inferred center or pivot outside calibrated support."
        if unsafe:
            if continuous:
                warnings.append(unsafe)
                return result
            # Refit in the actual image so values, states, residual and pivot
            # all use one frame. Relabeling rectified distances would be wrong.
            image_only = analyze_motion([dict(s, H=None) for s in samples], options)
            image_only["warnings"].insert(0, unsafe + " Refit in image space.")
            return image_only
    if continuous and not _continuous_model(
        samples, tracks, groups, rows, cut, factor, constraint, values
    ):
        warnings.append(
            "No continuous in-plane motion with stable pose and adequate movement in both intervals."
        )
        return result
    if constraint["type"] == "fixed":
        warnings.append(
            "No resolved relative motion in tracked features. A joint may have stayed still."
        )
    if values is not None:
        for (i, obs, _), v in zip(rows, values):
            states[i].update(obs, value=round(float(v), 5))
    result.update(status="candidate", constraints=[constraint])
    return result
