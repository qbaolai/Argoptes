"""Per-appearance video metrology. Image-space, plane and spatial scopes stay separate."""

from itertools import combinations

import cv2 as cv
import numpy as np


def _limit(opts):
    goal = 0.2 if opts.get("moving") is True else 0.5
    value = float(opts.get("limit_mm", goal))
    if not 0.001 <= value <= 10:
        raise ValueError("limit_mm must be in [0.001, 10]")
    return min(goal, value)


def _map(H, uv):
    q = np.c_[uv, np.ones(len(uv))] @ np.asarray(H).T
    z = q[:, 2:]
    if not np.isfinite(q).all() or z.min() <= 1e-8 and z.max() >= -1e-8:
        raise ValueError("Plane horizon crosses the region")
    return q[:, :2] / z


def _norm(a):
    return np.linalg.norm(a, axis=-1)


def _kernel(p, centers, scale):
    delta = (p[:, None] - centers) / scale
    return np.exp(-0.5 * np.sum(delta**2, axis=-1))


def _weights(p, target, scale):
    # A one-square length scale smooths local paper and lens residuals.
    K = _kernel(p, p, scale)
    return np.linalg.solve(K + 0.15 * np.eye(len(p)), p - target)


def _warp(uv, xy, p, scale):
    """Evaluate the correction on four internal folds, never the external checks."""
    if len(uv) < 12 or _norm(p - xy).max() > 1.0:
        return None
    folds = np.arange(len(uv)) % 4
    scores = []
    for j in range(4):
        fit = folds != j
        H = cv.findHomography(uv[fit], xy[fit])[0]
        if H is None:
            return None
        centers = _map(H, uv[fit])
        weights = _weights(centers, xy[fit], scale)
        q = _map(H, uv[~fit])
        err = q - xy[~fit]
        scores.append(
            np.c_[_norm(err), _norm(err - _kernel(q, centers, scale) @ weights)]
        )
    plain, local = np.vstack(scores).mean(0)
    if plain < 0.10 or local >= 0.90 * plain:
        return None
    weights = _weights(p, xy, scale)
    # Bound the maximum Jacobian norm of the residual over the entire plane.
    if (
        not np.isfinite(weights).all()
        or _norm(weights).sum() * np.exp(-0.5) / scale >= 0.45
    ):
        return None
    return {
        "scale_mm": scale,
        "centers_mm": p.tolist(),
        "weights": weights.tolist(),
        "validation_mm": [float(plain), float(local)],
    }


def _offset(warp, points):
    return (
        _kernel(points, np.array(warp["centers_mm"]), warp["scale_mm"])
        @ warp["weights"]
    )


def image_to_plane(calibration, points):
    """Map Nx2 decoded pixels into nominal board coordinates in mm."""
    q = _map(calibration["H"], points)
    warp = calibration.get("warp")
    return q - _offset(warp, q) if warp else q


def plane_to_image(calibration, points):
    """Invert the bounded local correction before applying the inverse homography."""
    xy = np.asarray(points, float)
    warp = calibration.get("warp")
    q = xy
    if warp:
        for _ in range(24):
            step = xy + _offset(warp, q)
            if _norm(step - q).max() < 1e-8:
                break
            q = step
        else:
            raise ValueError("Unstable inverse warp")
    return _map(np.linalg.inv(calibration["H"]), q)


def _plane(fit, check, shape, limit, source, marker_count=0, square=24.0):
    """Fit in board units. No check point enters fitting or model selection."""
    fit, check = np.asarray(fit, float), np.asarray(check, float)
    if any(a.ndim != 2 or a.shape[1] != 4 for a in (fit, check)):
        return None
    both = np.vstack((fit, check))
    if len(fit) < 6 or len(check) < 2 or not np.isfinite(both).all():
        return None
    if not ((both[:, :2] >= 0) & (both[:, :2] < shape[1::-1])).all():
        return None
    for group in (both[:, :2], both[:, 2:]):
        if len(np.unique(group, axis=0)) < len(group):
            return None
    uv, xy = fit[:, :2], fit[:, 2:]
    H = cv.findHomography(uv, xy)[0]
    if H is None or np.linalg.cond(H) > 1e8:
        return None
    hull = cv.convexHull(uv.astype("f"))[:, 0]
    if cv.contourArea(hull) < 1000:
        return None
    try:
        projected = _map(H, uv)
        if _norm(projected - xy).max() > 2:
            return None
        warp = _warp(uv, xy, projected, square) if source == "charuco" else None
        model = {"H": H.tolist(), "warp": warp}
        plain_err = _norm(_map(H, check[:, :2]) - check[:, 2:])
        errors = _norm(image_to_plane(model, both[:, :2]) - both[:, 2:])
        test_px = _norm(plane_to_image(model, check[:, 2:]) - check[:, :2])
    except (ValueError, np.linalg.LinAlgError):
        return None
    train_err = float(errors[: len(fit)].max())
    test_err = float(errors[len(fit) :].max())
    mm_ok = bool(max(train_err, test_err) <= limit)
    return {
        **model,
        "distortion": bool(warp),
        "source": source,
        "marker_count": int(marker_count),
        "used_px": uv.tolist(),
        "used_mm": xy.tolist(),
        "check_px": check[:, :2].tolist(),
        "check_mm": check[:, 2:].tolist(),
        "hull_px": hull.tolist(),
        "fit_max_mm": train_err,
        "holdout_mm": test_err,
        "linear_holdout_mm": float(plain_err.max()),
        "holdout_px": float(test_px.max()),
        "rejected": 0,
        "nominal": mm_ok,
        "valid": bool(mm_ok and test_px.max() <= 2.0),
    }


def board(image, options):
    """C01 by default. Use image_to_plane to include any local correction."""
    if options.get("board") in (False, "none"):
        return None
    cfg = options.get("charuco", {})
    size = tuple(cfg.get("size", (7, 10)))
    square, marker = float(cfg.get("square_mm", 24)), float(cfg.get("marker_mm", 16))
    if not (
        len(size) == 2
        and all(type(i) is int and 3 <= i <= 20 for i in size)
        and size[0] * size[1] <= 100
        and 0 < marker < square < 1e4
    ):
        raise ValueError("Invalid DICT_4X4_50 ChArUco geometry")
    ar = cv.aruco
    model = ar.CharucoBoard(
        size, square, marker, ar.getPredefinedDictionary(ar.DICT_4X4_50)
    )
    model.setLegacyPattern(cfg.get("legacy") is True)
    params = ar.DetectorParameters()
    params.cornerRefinementMethod = ar.CORNER_REFINE_SUBPIX
    detector = ar.CharucoDetector(model, detectorParams=params)
    pts, ids, corners, tags = detector.detectBoard(image)
    if tags is None:
        return None
    tags = tags.ravel()
    known = np.flatnonzero(tags < len(model.getIds()))
    n = len(known)
    if n < 4 or len(np.unique(tags[known])) != n:
        return None
    if ids is not None and len(ids) >= 12:
        # Independent check intersections, interleaved by board ID before fitting.
        order = np.argsort(ids.ravel())
        rows = np.c_[
            pts[order, 0], model.getChessboardCorners()[ids.ravel()[order], :2]
        ]
        hold = np.arange(len(order)) % 4 == 1
        source = "charuco"
    else:
        # In partial views there may be few intersections. Hold out whole tags.
        order = known[np.argsort(tags[known])]
        xy = np.array(model.getObjPoints())[tags[order], :, :2]
        uv = np.asarray(corners).reshape(-1, 4, 2)[order]
        rows = np.concatenate((uv, xy), axis=2).reshape(-1, 4)
        hold = np.repeat(np.arange(n) % 4 == 1, 4)
        source = "charuco_tags"
    diagnostics = {}
    if source == "charuco":
        # Use the local pitch to avoid sampling the next edge at low resolution.
        fit = rows[~hold]
        adjacent = np.isclose(_norm(fit[:, None, 2:] - fit[None, :, 2:]), square)
        pitch = _norm(fit[:, None, :2] - fit[None, :, :2])[adjacent]
        if len(fit) >= 12 and len(pitch) >= 12 and pitch.min() >= 36:
            # Re-localize each intersection independently. A true checker corner
            # has a strong second harmonic on a small circle, unlike an edge.
            gray = cv.cvtColor(image, cv.COLOR_BGR2GRAY) if image.ndim == 3 else image
            smooth = cv.GaussianBlur(gray, (5, 5), 0.8)
            raw = rows[:, :2].astype(np.float32).copy()
            rows[:, :2] = cv.cornerSubPix(
                smooth,
                raw.copy(),
                (4, 4),
                (-1, -1),
                (cv.TERM_CRITERIA_EPS | cv.TERM_CRITERIA_MAX_ITER, 40, 0.001),
            )
            t = np.arange(16) * np.pi / 8
            xy = rows[~hold, None, :2] + 5 * np.stack([np.cos(t), np.sin(t)], axis=-1)
            values = cv.remap(smooth, xy.astype(np.float32), None, cv.INTER_LINEAR)
            spectrum = np.abs(np.fft.rfft(values, axis=1)) / 16
            good = (spectrum[:, 2] > 20) & (spectrum[:, 1] < 0.40 * spectrum[:, 2])
            retain = np.ones(len(rows), bool)
            # All assigned check IDs remain in the check fold.
            if good.sum() >= max(12, 0.85 * len(good)):
                retain[~hold] = good
            # Compare the two localization methods on the same retained
            # training IDs. The independent check fold never selects a model.
            fit_rows = rows[retain & ~hold]

            def scatter(points):
                H = cv.findHomography(points, fit_rows[:, 2:])[0]
                if H is None:
                    return np.inf
                try:
                    return float(
                        np.sqrt(np.mean(_norm(_map(H, points) - fit_rows[:, 2:]) ** 2))
                    )
                except ValueError:
                    return np.inf

            old_err = scatter(raw[retain & ~hold])
            new_err = scatter(fit_rows[:, :2])
            refine = new_err < old_err
            if not refine:
                rows[:, :2] = raw
            diagnostics = {
                "corner_localization": "subpixel" if refine else "native",
                "rejected": int((~retain).sum()),
                "excluded_mm": rows[~retain, 2:].tolist(),
                "original_px": raw.tolist(),
                "refinement": "checker_harmonic",
            }
            rows, hold = rows[retain], hold[retain]
    result = _plane(
        rows[~hold], rows[hold], image.shape, _limit(options), source, n, square
    )
    if result:
        result.update(square_mm=square, marker_mm=marker, **diagnostics)
    return result


def _flow(a, b, points):
    p = np.asarray(points, "f").reshape(-1, 2)
    params = {"winSize": (21, 21), "maxLevel": 3}
    u, valid, _ = cv.calcOpticalFlowPyrLK(a, b, p, None, **params)
    back, good, _ = cv.calcOpticalFlowPyrLK(b, a, u, None, **params)
    return u, (valid.ravel() & good.ravel()).astype(bool) & (_norm(back - p) < 0.6)


def _pixels(sample):
    """Allow the studio to page keyframes from its lossless evidence cache."""
    pixels = sample["image"]
    return pixels() if callable(pixels) else pixels


def _gray(sample):
    return cv.cvtColor(_pixels(sample), cv.COLOR_BGR2GRAY)


def _within(points, poly, margin=0):
    contour = np.asarray(poly, "f")
    return np.array(
        [
            cv.pointPolygonTest(contour, tuple(p), True) >= -margin
            for p in np.asarray(points, float)
        ]
    )


def _bridge(samples, index, limit):
    """Only bridge bracketed gaps. Never promote propagated checks to direct ones."""
    target = samples[index]
    gray = _gray(target)
    maps = []
    for sign in (-1, 1):
        for i in range(index + sign, len(samples) if sign > 0 else -1, sign):
            s = samples[i]
            ref = s["calibration"]
            if (
                not ref
                or not ref["valid"]
                or ref["source"] not in ("charuco", "charuco_tags")
            ):
                continue
            if (
                s.get("time_s") is None
                or target.get("time_s") is None
                or abs(s["time_s"] - target["time_s"]) > 1.5
                or gray.shape != _pixels(s).shape[:2]
            ):
                return None
            px = ref["used_px"] + ref["check_px"]
            xy = ref["used_mm"] + ref["check_mm"]
            tracked, good = _flow(_gray(s), gray, px)
            good &= ~_within(tracked, target["polygon"], 3)
            good &= ~_within(px, s["polygon"], 3)
            rows = np.c_[tracked, xy]
            fit = np.arange(len(px)) < len(ref["used_px"])
            result = _plane(
                rows[good & fit], rows[good & ~fit], gray.shape, limit, "optical_flow"
            )
            if not result or not result["valid"]:
                return None
            result["from_frame"] = s["frame"]
            maps.append(result)
            break
    if len(maps) != 2:
        return None
    try:
        a, b = [_map(m["H"], target["polygon"]) for m in maps]
    except ValueError:
        return None
    discrepancy = float(_norm(a - b).max())
    if discrepancy > limit:
        return None
    return dict(
        maps[0],
        bracket=[m["from_frame"] for m in maps],
        bridge_delta_mm=discrepancy,
        valid=False,
    )


def _box(contour):
    box = cv.boxPoints(cv.minAreaRect(np.asarray(contour, "f"))).astype(float)
    # Opposing support lines of the box, marked at their midpoints.
    mid = (box + np.roll(box, 1, axis=0)) / 2
    return box, sorted(
        [mid[[0, 2]], mid[[1, 3]]], key=lambda pair: -_norm(pair[1] - pair[0])
    )


def _crossing(signal, threshold, offsets):
    cross = (signal[:, 1:] < threshold[:, None]) & (
        signal[:, :-1] >= threshold[:, None]
    )
    row = np.flatnonzero(cross.sum(1) == 1)
    idx = np.argmax(cross[row], axis=1)
    a, b = signal[row, idx], signal[row, idx + 1]
    position = offsets[idx] + (offsets[1] - offsets[0]) * (a - threshold[row]) / (a - b)
    result = np.full(len(signal), np.nan)
    result[row] = position
    return result


def _side(image, cal, centers, normal, kernel, luminance, radius, crest=False):
    offsets = np.linspace(-radius, radius, 33)
    lines = centers[:, None, :] + offsets[None, :, None] * normal
    xy = plane_to_image(cal, lines.reshape(-1, 2)).reshape(lines.shape).astype("f")
    if not np.all((xy >= 0) & (xy < np.array(image.shape[1::-1]) - 1)):
        return None
    pixels = cv.remap(image, xy[:, :, 0], xy[:, :, 1], cv.INTER_LINEAR)
    signal = cv.transform(pixels.astype("f"), kernel)
    inner = np.median(signal[:, :5], axis=1)
    outer = np.median(signal[:, -5:], axis=1)
    if crest:
        # First strong transition after the object interior, before a printed edge.
        change = signal - inner[:, None]
        leading = np.argmax(abs(change) > 36, axis=1)
        row = np.arange(len(change))
        amplitude = change * np.sign(change[row, leading])[:, None]
        reverse = np.maximum.accumulate(amplitude, axis=1) - amplitude > 26
        end = np.argmax(reverse, axis=1)
        valid = np.arange(signal.shape[1])[None, :] < end[:, None]
        peak = np.argmax(np.where(valid, amplitude, 0), axis=1)
        good = (leading >= 7) & (leading <= 21) & (peak >= 15) & (peak <= 29)
        good &= (amplitude[row, peak] > 52) & (peak > leading)
        signal = signal[
            row[:, None], np.minimum(peak[:, None], np.arange(signal.shape[1]))
        ]
        outer = signal[:, -1]
    if luminance:
        # Printed background may be brighter or darker than the object.
        # Use the local sign, reject insufficient contrast and busy profiles.
        contrast = inner - outer
        stable = np.ptp(signal[:, :5], axis=1) < 24
        stable &= np.ptp(signal[:, -5:], axis=1) < 28
        stable &= np.abs(contrast) > 30
        if crest:
            stable &= good
        # Ignore a profile crossing a printed edge in addition to
        # the object. Change must be monotone within a noise band.
        signed = signal * np.sign(contrast)[:, None]
        stable &= np.max(signed - np.minimum.accumulate(signed, axis=1), axis=1) < 18
        signal = (signal - outer[:, None]) / np.where(stable, contrast, 1)[:, None]
        inner, outer = stable.astype(float), np.zeros(len(stable))
    threshold = (inner + outer) / 2
    positions = _crossing(signal, threshold, offsets)
    ok = (inner > 0.5) & (outer < 0.3) & np.isfinite(positions)
    if luminance:
        if ok.sum() < 25 or np.ptp(np.flatnonzero(ok)) < 36:
            return None
    elif ok.sum() < 43 or min(chunk.sum() for chunk in np.split(ok, 4)) < 6:
        return None
    pos = positions[ok]
    shift = np.median(pos)
    mad = np.median(abs(pos - shift))
    p85 = np.percentile(abs(pos - shift), 85)
    if (
        mad > (0.17 if luminance else 0.28)
        or abs(shift) > min(1.0, radius * 0.6)
        or (luminance and p85 > 0.34)
    ):
        return None
    stats = {
        "samples": int(ok.sum()),
        "mad_mm": float(mad),
        "offset_mm": float(shift),
        "radius_mm": radius,
        "p85_mm": float(p85),
    }
    if crest:
        if mad > 0.10 or p85 > 0.21 or abs(shift) > 0.35 or ok.sum() < 32:
            return None
        stats["first_peak"] = True
    elif luminance and radius >= 0.95:
        trials = []
        for q in (0.3, 0.7):
            model = _crossing(signal[ok], np.full(len(pos), q), offsets)
            if np.isfinite(model).sum() < 0.85 * len(pos):
                return stats
            trials.append(np.nanmedian(model))
        # Check spread between blocks distributed along the whole edge.
        bins = [
            p[m]
            for p, m in zip(np.split(positions, 4), np.split(ok, 4))
            if m.sum() >= 4
        ]
        if len(bins) >= 3:
            stats.update(
                threshold_mm=float(max(abs(x - shift) for x in trials)),
                block_mm=float(max(abs(np.median(p) - shift) for p in bins)),
            )
    return stats


def _supported_sides(sample, plane, box, spans, cal, luminance=False):
    """Fit a filled rectangle using four consistent sets of edge profiles."""
    if (not luminance and not sample.get("native_refined")) or "color" not in sample:
        return None
    origin = box.mean(0)
    vectors = np.array([b - a for a, b in spans])
    lengths = _norm(vectors)
    if (
        lengths.min() < 6
        or cv.contourArea(plane.astype("f"))
        < (0.91 if luminance else 0.97) * lengths.prod()
    ):
        return None
    directions = vectors / lengths[:, None]
    chroma = np.asarray(sample["color"], float)
    chroma = chroma - chroma.mean()
    if not luminance and _norm(chroma) < 24:
        return None
    # Subtracting the mean rejects the black and white background. Sample
    # symmetric normal profiles in mm, mapping each point back to native pixels.
    kernel = (
        np.array([0.114, 0.587, 0.299]) if luminance else chroma / (chroma @ chroma)
    ).astype("f")[None, :]
    shifts = np.empty((2, 2))
    proof = []
    image = _pixels(sample)
    for j in range(2):
        along = origin + np.linspace(-0.42, 0.42, 72)[:, None] * vectors[1 - j]
        for k, sign in enumerate((-1, 1)):
            centers = along + sign * vectors[j] / 2
            for radius in (0.95, 0.62) if luminance else (2.0,):
                stats = _side(
                    image, cal, centers, sign * directions[j], kernel, luminance, radius
                )
                if stats:
                    break
            if not stats and luminance:
                stats = _side(
                    image,
                    cal,
                    centers,
                    sign * directions[j],
                    kernel,
                    luminance,
                    0.95,
                    True,
                )
            if not stats:
                return None
            shifts[j, k] = stats["offset_mm"]
            proof.append(dict(axis=j, sign=sign, **stats))
    center = origin + (shifts[:, 1] - shifts[:, 0]) @ directions / 2
    half = (lengths + shifts.sum(1))[:, None] * directions / 2
    boundary = center + np.array([[-1, -1], [-1, 1], [1, 1], [1, -1]]) @ half
    refined = [np.stack((center - d, center + d)) for d in half]
    return boundary, sorted(refined, key=lambda pair: -_norm(pair[1] - pair[0])), proof


def _profile_check(stats, scale):
    """Worst opposed side shifts under luma and spatial perturbations, in mm."""
    if len(stats) != 4 or not all("threshold_mm" in s for s in stats):
        return None

    # Keep a quantization floor of one uniform pixel's standard deviation
    # per side. Do not divide by profile count (neighboring pixels correlate).
    def excursion(s):
        return max(scale / np.sqrt(12), s["threshold_mm"], s["block_mm"], s["p85_mm"])

    return float(
        max(sum(excursion(s) for s in stats if s["axis"] == j) for j in (0, 1))
    )


def _row(s, name, p, value, unit, scope, conditional=False, **details):
    return dict(
        frame=int(s["frame"]),
        time_s=None if s.get("time_s") is None else float(s["time_s"]),
        feature=name,
        endpoints=np.asarray(p).tolist(),
        value=float(value),
        unit=unit,
        scope=scope,
        conditional=bool(conditional),
        **details,
    )


def _contour(s, opts, result):
    polygon = np.asarray(s["polygon"], float)
    warnings = result["warnings"]
    rows = result["measurements"]
    im = _pixels(s)
    area = abs(cv.contourArea(polygon.astype("f")))
    if area < 1:
        warnings.append("DEGENERATE_CONTOUR")
        return
    box, spans = _box(polygon)
    clipped = bool(
        s.get("clipped")
        or np.any((polygon <= 0) | (polygon >= np.array(im.shape[1::-1]) - 1))
    )
    geo = {
        "frame": int(s["frame"]),
        "box_px": box.tolist(),
        "area_px2": area,
        "clipped": clipped,
        "box_mm": None,
        "projected_box_px": None,
        "contour_mm": None,
        "extrapolated": None,
    }
    result["geometry"].append(geo)
    names = ("length", "width")
    for name, pair in zip(names, spans):
        rows.append(
            _row(s, name, pair, _norm(pair[1] - pair[0]), "px", "image_contour")
        )
    if clipped:
        warnings.append("CONTOUR_CLIPPED")
    if s.get("hand_near"):
        warnings.append("POSSIBLE_OCCLUSION")
    cal = s["calibration"]
    if not cal:
        warnings.append("NO_PLANE_REFERENCE")
        return
    bridge = cal["source"] == "optical_flow"
    if bridge:
        warnings.append("FLOW_BRIDGE_DIAGNOSTIC_ONLY")
        geo["bridge"] = cal
    elif not cal["valid"] and not cal.get("nominal"):
        warnings.append("BOARD_CHECK_FAILED")
        return
    elif not cal["valid"]:
        warnings.append("PIXEL_CHECK_FAILED_PROJECTION_ONLY")
    try:
        plane = image_to_plane(cal, polygon)
        metric, spans = _box(plane)
        geo["estimator"] = "extrema"
        supported = None
        if not (bridge or clipped or s.get("hand_near")):
            candidate = s.get("gray_candidate")
            if candidate or s.get("native_refined"):
                trace = (
                    image_to_plane(cal, np.asarray(candidate, float))
                    if candidate
                    else plane
                )
                box0, spans0 = _box(trace) if candidate else (metric, spans)
                supported = _supported_sides(
                    s, trace, box0, spans0, cal, luminance=True
                )
                if supported:
                    geo.update(estimator="luma_midpoint", extreme_box_mm=box0.tolist())
                elif not candidate:
                    supported = _supported_sides(s, plane, metric, spans, cal)
                    if supported:
                        geo.update(
                            estimator="chroma_midpoint", extreme_box_mm=metric.tolist()
                        )
        if supported:
            metric, spans, geo["edge_support"] = supported
        projected = plane_to_image(cal, metric)
        # Perturb each decoded contour location by one pixel along x/y.
        J = np.stack(
            [image_to_plane(cal, polygon + e) - plane for e in np.eye(2)], axis=-1
        )
        scale = float(np.linalg.svd(J, compute_uv=False).max())
    except (ValueError, np.linalg.LinAlgError):
        warnings.append("UNSTABLE_PLANE")
        return
    extrapolated = not _within(polygon, cal["hull_px"]).all()
    if supported and not _within(projected, cal["hull_px"]).all():
        extrapolated = True
    if extrapolated:
        warnings.append("OUTSIDE_REFERENCE_HULL")
    if opts.get("verified_plane") is not True:
        warnings.append("COPLANARITY_UNVERIFIED")
    if opts.get("print_verified") is not True:
        warnings.append("PRINT_SCALE_UNVERIFIED")
    sd_px = float(opts.get("sd_px", 0.5))
    native = True if supported else s.get("native_refined")
    geo["native_edges"] = native
    if native is False:
        warnings.append("UNREFINED_SILHOUETTE")
    if not native:
        sd_px *= max(1.0, *s.get("pixel_scale", [1, 1]))
    sensitivity = 2 * sd_px * scale
    if (
        supported
        and geo["estimator"] == "luma_midpoint"
        and "sd_px" not in opts
        and not opts.get("moving")
        and _limit(opts) >= 0.5
    ):
        test = _profile_check(geo["edge_support"], scale)
        if test is not None:
            geo.update(pixel_sensitivity_mm=sensitivity, profile_sensitivity_mm=test)
            if (
                sensitivity > _limit(opts)
                and test <= _limit(opts)
                and sensitivity <= 0.75
            ):
                sensitivity = test
                geo["profile_required"] = True
    if sensitivity > _limit(opts):
        warnings.append("WEAK_CONTOUR_RESOLUTION")
    release = (
        opts.get("verified_plane") is True
        and opts.get("print_verified") is True
        and cal["valid"]
        and native is not False
        and not (extrapolated or bridge or clipped or s.get("hand_near"))
        and sensitivity <= _limit(opts)
        and max(cal["holdout_mm"], cal["fit_max_mm"]) <= _limit(opts)
    )
    geo.update(
        contour_mm=plane.tolist(),
        box_mm=metric.tolist(),
        projected_box_px=projected.tolist(),
        extrapolated=extrapolated,
        area_mm2=abs(cv.contourArea(plane.astype("f"))),
        scope="board_projection",
    )
    for name, pair in zip(names, spans):
        endpoints = plane_to_image(cal, pair)
        rows.append(
            _row(
                s,
                name,
                endpoints,
                _norm(pair[1] - pair[0]),
                "mm",
                "verified_plane" if release else "board_projection",
                release,
                holdout_mm=cal["holdout_mm"],
                sensitivity_mm=sensitivity,
                source=cal["source"],
            )
        )


def _camera(sample, K, limit):
    """Pose and derivative of projected pixels wrt all fitted calibration pixels."""
    cal = sample["calibration"]
    xy = np.array(cal["used_mm"])
    X = np.c_[xy, np.zeros(len(xy))]
    pix = np.array(cal["used_px"])
    ok, r, t = cv.solvePnP(X, pix, K, None)
    if not ok:
        return None
    R = cv.Rodrigues(r)[0]
    C = (-R.T @ t).ravel()
    if C[2] >= 0 or np.min(X @ R[2] + t[2]) <= 0:
        return None
    P = K @ np.column_stack((R, t))
    test = np.asarray(cal["check_mm"])
    observed = np.asarray(cal["check_px"])
    check_mm = float(_norm(_map(np.linalg.inv(P[:, [0, 1, 3]]), observed) - test).max())
    pred, jac = cv.projectPoints(X, r, t, K, None)
    if check_mm > limit or _norm(pred[:, 0] - pix).max() > 2:
        return None
    inverse = np.linalg.pinv(jac[:, :6])

    def influence(point):
        return cv.projectPoints(point[None], r, t, K, None)[1][:, :6] @ inverse

    return (P, C, influence), check_mm


def _intrinsics(samples, opts):
    h, w = _pixels(samples[0]).shape[:2]
    if "camera_matrix" in opts:
        K = np.asarray(opts["camera_matrix"], float)
        if (
            K.shape != (3, 3)
            or not np.isfinite(K).all()
            or K[0, 1] != 0
            or K[1, 0] != 0
            or not np.array_equal(K[2], [0, 0, 1])
            or min(K[0, 0], K[1, 1]) <= 0
        ):
            raise ValueError("Expected a pinhole camera_matrix in decoded pixels")
        return K
    # Shared centered, square-pixel hypothesis. Reserve the final frame.
    cx, cy = (w - 1) / 2, (h - 1) / 2
    equations = []
    for sample in samples[:-1]:
        H = np.linalg.inv(sample["calibration"]["H"])
        H[:2] -= np.outer([cx, cy], H[2])
        a, b = H[:, :2].T / np.linalg.norm(H[:2, :2])
        equations.extend(
            [
                (a[2] * b[2], -a[:2] @ b[:2]),
                (a[2] ** 2 - b[2] ** 2, b[:2] @ b[:2] - a[:2] @ a[:2]),
            ]
        )
    A, B = np.array(equations).T
    if np.linalg.norm(B) < 0.025 or A @ B <= 0:
        return None
    f = float(np.sqrt((A @ B) / (A @ A)))
    if not 0.25 * max(h, w) <= f <= 6 * max(h, w):
        return None
    return np.array([[f, 0, cx], [0, f, cy], [0, 0, 1.0]])


def _automatic(samples):
    """Track only interior texture. Track IDs are hypotheses, never physical IDs."""
    previous = _gray(samples[0])
    mask = np.zeros_like(previous)
    cv.fillPoly(mask, [np.asarray(samples[0]["polygon"], np.int32)], 255)
    p = cv.goodFeaturesToTrack(
        previous, 48, 0.015, 8, mask=cv.erode(mask, np.ones((13, 13), "uint8"))
    )
    if p is None:
        return {}
    p = p[:, 0]
    names = np.array([f"T{i}" for i in range(len(p))])
    tracks = {}
    for i, s in enumerate(samples):
        if i:
            gray = _gray(s)
            p, good = _flow(previous, gray, p)
            good &= _within(p, s["polygon"], -3)
            p, names = p[good], names[good]
            if len(p) < 2:
                return {}
            previous = gray
        tracks[str(s["frame"])] = dict(zip(names, p))
    return tracks


def _spatial(samples, opts, result):
    from rigsolve import _intersect, _span

    warnings = result["warnings"]
    info = result["spatial"]
    tracks = opts.get("tracks", {})
    manual = bool(tracks)
    views = [
        s
        for s in samples
        if s["calibration"]
        and s["calibration"]["valid"]
        and not s["calibration"].get("distortion")
        and (not manual or str(s["frame"]) in tracks)
    ]
    if len(views) < 3 or len({_pixels(s).shape for s in views}) > 1:
        warnings.append("NEED_THREE_CALIBRATED_VIEWS")
        return
    K = _intrinsics(views, opts)
    if K is None:
        warnings.append("INTRINSICS_UNRESOLVED")
        return
    if not manual:
        warnings.append("AUTOMATIC_TRACK_IDS_UNVERIFIED")
        tracks = _automatic(views)
    if not tracks:
        warnings.append("NO_STABLE_INTERIOR_TRACKS")
        return
    if "camera_matrix" not in opts or opts.get("undistorted") is not True:
        warnings.append("CAMERA_MODEL_UNVERIFIED")
    info.update(
        camera_matrix=K.tolist(),
        holdout_frame=views[-1]["frame"],
        fit_frames=[s["frame"] for s in views[:-1]],
        pose_checks_mm=[],
    )
    limit = _limit(opts)
    cams = []
    for s in views:
        pose = _camera(s, K, limit)
        if pose is None:
            warnings.append("POSE_CHECK_FAILED")
            return
        cam, error = pose
        cams.append(cam)
        info["pose_checks_mm"].append(error)
    marks = [tracks[str(s["frame"])] for s in views]
    names = set.intersection(*(set(item) for item in marks))
    if len(names) > 120:
        raise ValueError("At most 120 tracked landmarks per appearance")
    xyz, sens = {}, {}
    for name in sorted(names):
        positions = np.asarray([t[name] for t in marks], float)
        if positions.shape != (len(views), 2) or not np.isfinite(positions).all():
            raise ValueError("Expected tracked points in decoded pixels")
        if not all(
            _within([p], s["polygon"], 2)[0]
            and _within([p], s["calibration"]["hull_px"])[0]
            for p, s in zip(positions, views)
        ):
            warnings.append("TRACK_OUTSIDE_SUPPORT")
            continue
        x, angle, err, gain = _intersect(dict(enumerate(positions[:-1])), cams[:-1])
        if x is None or angle < 8:
            warnings.append("WEAK_TRIANGULATION")
            continue
        P, C, _ = cams[-1]
        prediction = P @ np.r_[x, 1]
        if prediction[2] <= 0:
            warnings.append("INVALID_DEPTH")
            continue
        hold_px = float(_norm(prediction[:2] / prediction[2] - positions[-1]))
        # Perpendicular distance to the observed validation ray. It does not
        # constrain depth along that ray. Reject repeated camera directions.
        ray = np.linalg.solve(P[:, :3], np.r_[positions[-1], 1])
        ray /= _norm(ray)
        hold_mm = float(_norm(np.cross(x - C, ray)))
        separation = min(
            _norm(np.cross((x - c) / _norm(x - c), ray)) for _, c, _ in cams[:-1]
        )
        ok = (
            separation >= np.sin(np.deg2rad(3))
            and hold_mm <= limit
            and hold_px <= 2
            and err.max() <= 2
            and x[2] <= limit
        )
        info["checks"][name] = {
            "fit_angle_deg": angle,
            "holdout_ray_mm": hold_mm,
            "fit_max_px": float(err.max()),
            "holdout_px": hold_px,
            "pixels": positions.tolist(),
            "passed": bool(ok),
        }
        if not ok:
            warnings.append("SPATIAL_CHECK_FAILED")
            continue
        xyz[name], sens[name] = x, gain
        info["points_mm"][name] = x.tolist()
    pairs = opts.get("lengths") if manual else None
    if not pairs and len(xyz) >= 2:
        # Do not label the visible texture extent as the size of a whole object.
        pairs = [
            max(
                combinations(xyz, 2),
                key=lambda pair: _norm(xyz[pair[1]] - xyz[pair[0]]),
            )
        ]
    if not pairs:
        warnings.append("NO_CHECKED_POINT_PAIR")
        return
    if len(pairs) > 120:
        raise ValueError("At most 120 requested landmark lengths")
    for a, b in pairs:
        if a not in xyz or b not in xyz or _norm(xyz[a] - xyz[b]) < 1e-6:
            warnings.append("UNRESOLVED_LANDMARK_PAIR")
            continue
        d = _span(a, b, xyz, sens, float(opts.get("sd_px", 0.5)))
        sd = d["conditional_sd_mm"]
        if 1.96 * sd > limit:
            warnings.append("WEAK_SPATIAL_RESOLUTION")
        release = (
            manual
            and "camera_matrix" in opts
            and opts.get("undistorted") is True
            and opts.get("print_verified") is True
            and 1.96 * sd <= limit
        )
        result["measurements"].append(
            _row(
                views[-1],
                f"{a}-{b}",
                [marks[-1][a], marks[-1][b]],
                d["mm"],
                "mm",
                "verified_static" if release else "spatial_estimate",
                release,
                conditional_sd_mm=sd,
                ids=[a, b],
                fit_frames=info["fit_frames"],
                holdout_ray_mm=max(info["checks"][p]["holdout_ray_mm"] for p in (a, b)),
            )
        )


def _features(s, opts, result):
    segments = opts.get("features", {}).get(str(s["frame"]), [])
    if not isinstance(segments, list) or len(segments) > 120:
        raise ValueError("Provide up to 120 named spans per frame")
    rows = result["measurements"]
    warnings = result["warnings"]
    cal = s["calibration"]
    names = {"length", "width"}
    for segment in segments:
        name = segment.get("id")
        if (
            not isinstance(name, str)
            or not name.strip()
            or len(name) > 64
            or name in names
        ):
            raise ValueError("Expected a unique feature ID other than length or width")
        names.add(name)
        pair = np.asarray([segment["a"], segment["b"]], float)
        if (
            pair.shape != (2, 2)
            or not np.isfinite(pair).all()
            or _norm(pair[1] - pair[0]) < 1
            or not ((pair >= 0) & (pair < _pixels(s).shape[1::-1])).all()
        ):
            raise ValueError("Use two distinct feature endpoints in decoded pixels")
        if not _within(pair, s["polygon"], 2).all():
            warnings.append("FEATURE_OUTSIDE_APPEARANCE")
            continue
        rows.append(
            _row(s, name, pair, _norm(pair[1] - pair[0]), "px", "image_segment")
        )
        if not cal or not cal["nominal"]:
            continue
        try:
            q = image_to_plane(cal, pair)
            J = np.stack(
                [image_to_plane(cal, pair + e) - q for e in np.eye(2)], axis=-1
            )
            sensitivity = (
                2
                * float(opts.get("sd_px", 0.5))
                * float(np.linalg.svd(J, compute_uv=False).max())
            )
        except (ValueError, np.linalg.LinAlgError):
            warnings.append("UNSTABLE_FEATURE_PROJECTION")
            continue
        inside = _within(pair, cal["hull_px"]).all()
        if not inside:
            warnings.append("FEATURE_OUTSIDE_REFERENCE")
        if sensitivity > _limit(opts):
            warnings.append("WEAK_FEATURE_RESOLUTION")
        release = (
            opts.get("verified_plane") is True
            and opts.get("print_verified") is True
            and cal["valid"]
            and inside
            and not s.get("hand_near")
            and max(cal["holdout_mm"], cal["fit_max_mm"], sensitivity) <= _limit(opts)
        )
        rows.append(
            _row(
                s,
                name,
                pair,
                _norm(q[1] - q[0]),
                "mm",
                "verified_plane" if release else "board_projection",
                release,
                source=cal["source"],
                holdout_mm=cal["holdout_mm"],
                sensitivity_mm=sensitivity,
                plane_endpoints_mm=q.tolist(),
            )
        )


def _ticks(sample):
    """Find periodic rows in a reduced image. No unit, inferred pitch or scale."""
    from graduations import candidates, track

    image = _pixels(sample)
    h, w = image.shape[:2]
    ratio = min(1.0, 1024 / max(h, w))
    if ratio < 1:
        image = cv.resize(
            image, (round(w * ratio), round(h * ratio)), interpolation=cv.INTER_AREA
        )
    gray = cv.GaussianBlur(cv.cvtColor(image, cv.COLOR_BGR2GRAY), (3, 3), 0.65)
    th = cv.threshold(gray, 0, 255, cv.THRESH_BINARY | cv.THRESH_OTSU)[0]
    best = None
    for i, (points, normal) in enumerate(candidates(gray, float(np.clip(th, 85, 180)))):
        if i >= 12:
            break
        found = track(points, normal)
        if found is None:
            continue
        score, p, idx, _, axis, _, step = found
        if score < 14 or len(p) < 18 or np.count_nonzero(np.diff(idx) == 0):
            continue
        if best is None or score > best[0]:
            best = score, p[:, :2], step, axis
            if score > 0.80 * len(p):
                break
    if best is None:
        return None
    _, uv, step, axis = best
    scale = np.array([w, h]) / gray.shape[::-1]
    return {
        "frame": int(sample["frame"]),
        "count": len(uv),
        "ticks_px": ((uv + 0.5) * scale - 0.5).tolist(),
        "median_step_px": float(step * _norm(axis * scale)),
        "scope": "unscaled_ticks",
    }


def _ruler(s, v, result, limit):
    from graduations import detect
    from scale_check import assess, check_query, millimetres, span

    im = _pixels(s)
    warnings = result["warnings"]
    controls = v.get("numbered_spans", [])
    inferred = "tick_mm" not in v
    try:
        if inferred and len(controls) < 2:
            warnings.append("NEED_TWO_NUMBERED_SPANS")
            return
        cal = detect(
            im, 1.0 if inferred else millimetres(v["tick_mm"]), v.get("ruler_roi")
        )
        cal["decision"] = assess(cal, controls, inferred, im.shape)
    except ValueError as e:
        warnings.append("RULER_CHECK_FAILED " + str(e))
        return
    result["ruler_checks"].append(
        {
            "frame": s["frame"],
            "decision": cal["decision"],
            "numbered_spans": cal["numbered_spans"],
            "check_rms_mm": cal["check_rms_mm"],
            "tick_mm": cal["tick_mm"],
        }
    )
    if cal["decision"]["state"] != "conditional":
        warnings.append(cal["decision"]["reason"])
        return
    if cal["check_rms_mm"] > limit or any(
        abs(c["observed_mm"] - c["nominal_mm"]) > limit for c in cal["numbered_spans"]
    ):
        warnings.append("RULER_CHECK_OUTSIDE_LIMIT")
        return
    for i, segment in enumerate(v.get("segments", []), 1):
        try:
            uv, stations, length = span(cal, segment, im.shape)
        except ValueError as e:
            warnings.append("RULER_SEGMENT_FAILED " + str(e))
            continue
        reason = check_query(cal, stations)
        if reason != "PITCH_PLAUSIBLE":
            warnings.append(reason)
            continue
        if not _within(uv, s["polygon"], 2).all():
            warnings.append("RULER_QUERY_OUTSIDE_APPEARANCE")
            continue
        if s.get("hand_near") or s.get("clipped"):
            warnings.append("RULER_QUERY_OCCLUDED")
            continue
        result["measurements"].append(
            _row(
                s,
                segment.get("id", f"ruler_{i}"),
                uv,
                length,
                "mm",
                "ruler_axis",
                True,
                check_rms_mm=cal["check_rms_mm"],
            )
        )


def _require_repeatability(out, samples, rows):
    # Use the subpixel alternative only on a sequence of compatible, different views.
    usable = {s["frame"]: s["time_s"] for s in samples if s.get("time_s") is not None}
    qualified = {
        r["frame"]
        for r in rows
        if r["conditional"] and r["feature"] == "length" and "sensitivity_mm" in r
    }
    geos = [
        g
        for g in out["geometry"]
        if g["frame"] in usable
        and g["frame"] in qualified
        and g.get("profile_sensitivity_mm") is not None
        and g["profile_sensitivity_mm"] <= out["limit_mm"]
    ]
    affected = {g["frame"] for g in geos if g.get("profile_required")}
    required = {
        g["frame"]: g["pixel_sensitivity_mm"]
        for g in out["geometry"]
        if g.get("profile_required")
    }
    need = set(required)
    if not need:
        return
    axes = {
        k: [r["value"] for r in rows if r["feature"] == k and r["frame"] in qualified]
        for k in ("length", "width")
    }
    # Fractional centroid shifts reduce the risk of repeated pixel phase.
    centers = np.array([np.mean(g["projected_box_px"], axis=0) for g in geos])
    phase = np.mod(centers, 1.0)
    times = np.asarray([usable[g["frame"]] for g in geos], dtype=float)
    varied = False
    if len(phase) >= 3:
        delta = abs(phase[:, None] - phase[None, :])
        varied = bool(np.max(np.minimum(delta, 1 - delta)) >= 0.25)
    if (
        not qualified
        or not varied
        or not np.isfinite(times).all()
        or np.any(np.diff(times) <= 0)
        or len(np.unique(centers.round(3), axis=0)) < 3
        or any(np.ptp(x) > 0.2 for x in axes.values())
    ):
        affected.clear()
    for r in rows:
        if r["frame"] not in need or r["feature"] not in axes:
            continue
        r["pixel_sensitivity_mm"] = required[r["frame"]]
        if r["frame"] in affected:
            r.update(
                sensitivity_model="repeated_luma",
                support_frames=[g["frame"] for g in geos],
            )
        else:
            r.update(
                conditional=False,
                scope="board_projection",
                sensitivity_mm=required[r["frame"]],
            )
            out["warnings"].append("WEAK_CONTOUR_RESOLUTION")


def measure(samples, options):
    """Process one appearance. No file I/O, no cross-object or cross-cut pooling."""
    if not 0.05 <= float(options.get("sd_px", 0.5)) <= 5:
        raise ValueError("sd_px must be in [0.05, 5]")
    limit = _limit(options)
    out = {
        "measurements": [],
        "geometry": [],
        "constraints": [],
        "warnings": [],
        "spatial": {"points_mm": {}, "checks": {}},
        "ruler_checks": [],
        "auto_ruler": [],
        "independent_physical_validation": False,
        "limit_mm": limit,
    }
    warnings = out["warnings"]
    samples = sorted((dict(s) for s in samples), key=lambda s: s["frame"])
    if len({s["frame"] for s in samples}) != len(samples):
        raise ValueError("Use distinct decoded frame IDs within an appearance")
    rulers = options.get("rulers", {})
    for s in samples:
        if "calibration" not in s:
            s["calibration"] = board(_pixels(s), options)
    for index, s in enumerate(samples):
        if (
            s["calibration"] is None
            and 0 < index < len(samples) - 1
            and options.get("propagate_plane", True)
        ):
            s["calibration"] = _bridge(samples, index, limit)
        _contour(s, options, out)
        _features(s, options, out)
        key = str(s["frame"])
        if key in rulers:
            _ruler(s, rulers[key], out, limit)
        elif not s["calibration"] and options.get("auto_ruler", True):
            candidate = _ticks(s)
            if candidate:
                out["auto_ruler"].append(candidate)
                warnings.append("UNSCALED_TICKS")
    projected_rows = [
        r
        for r in out["measurements"]
        if r["scope"] in ("board_projection", "verified_plane")
    ]
    _require_repeatability(out, samples, projected_rows)
    failed = set()
    for name in dict.fromkeys(r["feature"] for r in projected_rows):
        projections = [r for r in projected_rows if r["feature"] == name]
        if len(projections) < 2:
            continue
        values = [r["value"] for r in projections]
        span = float(np.ptp(values))
        out["constraints"].append(
            {
                "feature": name,
                "scope": "board_projection",
                "frames": [r["frame"] for r in projections],
                "median_mm": float(np.median(values)),
                "range_mm": span,
                "within_limit": bool(span <= limit),
            }
        )
        if span > limit:
            warnings.append("PROJECTION_SPREAD")
            failed.update(
                ("length", "width") if name in ("length", "width") else (name,)
            )
    if options.get("verified_static") is True and options.get("moving") is not True:
        _spatial(samples, options, out)
    elif options.get("tracks") or options.get("lengths"):
        warnings.append("STATIC_POSE_REQUIRED")
    if options.get("verified_plane") is True and any(
        abs(x[2]) > limit for x in out["spatial"]["points_mm"].values()
    ):
        warnings.append("ELEVATED_LANDMARKS")
    for row in projected_rows:
        if row["feature"] in failed or "ELEVATED_LANDMARKS" in warnings:
            row.update(conditional=False, scope="board_projection")
    out["warnings"] = list(dict.fromkeys(warnings))
    out["conditional_observations"] = [
        r for r in out["measurements"] if r["conditional"]
    ]
    return out
