"""Checked planar circular rim candidates, with pixel evidence for every fit."""

import csv

import cv2 as cv
import numpy as np
from scipy.optimize import least_squares

from eyes10 import check, frame, points, save, transform
from rangefit import hashes


def calibration(options, correct):
    a = points(options["anchors"], 4, 4)
    b = points(options["checks"], 2, 4)
    check(len(a) + len(b) <= 256, "Use at most 256 reference points")
    pixel = correct(np.vstack((a[:, :2], b[:, :2])))
    world = np.vstack((a[:, 2:], b[:, 2:]))
    n = len(a)
    bases = []
    for data, minimum in ((pixel, 2), (world, 1e-6)):
        dist = np.linalg.norm(data[:, None] - data[None], axis=-1)
        check(
            np.min(dist[np.triu_indices(len(data), 1)]) > minimum,
            "Repeated or reused control points",
        )
        centered = data[:n] - data[:n].mean(axis=0)
        check(np.linalg.cond(centered) < 80, "Control points must span two axes")
        bases.append(centered / np.linalg.norm(centered, axis=0))

    # Reject degenerate quadrilaterals even when a numerical solver returns a matrix.
    x = np.c_[bases[0], np.ones(n)]
    z = np.zeros_like(x)
    design = np.vstack(
        [np.c_[x, z, -x * bases[1][:, :1]], np.c_[z, x, -x * bases[1][:, 1:]]]
    )
    sv = np.linalg.svd(design, compute_uv=False)
    check(sv[7] > sv[0] * 1e-4, "Reference geometry lacks independent directions")
    check(
        cv.contourArea(cv.convexHull(pixel[:n].astype("f"))) > 400,
        "Reference area too small",
    )
    forward, _ = cv.findHomography(world[:n], pixel[:n], 0)
    check(
        forward is not None
        and np.isfinite(forward).all()
        and np.linalg.matrix_rank(forward) == 3,
        "Unstable plane",
    )
    inverse = np.linalg.inv(forward)
    for samples, matrix in ((world, forward), (pixel, inverse)):
        w = np.c_[samples, np.ones(len(samples))] @ matrix[2]
        check(
            np.all(w * w[0] > 0) and np.min(abs(w)) > np.max(abs(w)) / 20,
            "Projective horizon near or inside control points",
        )

    limit = options.get("max_check_mm", 0.5)
    check(type(limit) in (float, int) and 0 < limit <= 5, "Invalid check limit")
    errors = np.linalg.norm(transform(pixel, inverse) - world, axis=1)
    check(max(errors[:n]) <= limit, "Anchor fit exceeds limit")
    check(max(errors[n:]) <= limit, "Independent check exceeds limit")
    meta = {
        "anchor_errors_mm": errors[:n].tolist(),
        "check_errors_mm": errors[n:].tolist(),
        "max_check_mm": float(max(errors[n:])),
        "mm_to_px": forward.tolist(),
    }
    return forward, inverse, cv.convexHull(world[:n].astype("f")), pixel, meta


def seeds(gray, inverse, hull, size):
    # Search on the original pixel grid. Only the contour is transformed to mm.
    _, t = cv.threshold(gray, 0, 255, cv.THRESH_BINARY | cv.THRESH_OTSU)
    canny = cv.Canny(gray, 30, 70, L2gradient=True)
    proposals = []
    for mask in (t, canny):
        for c in cv.findContours(mask, cv.RETR_LIST, cv.CHAIN_APPROX_NONE)[0]:
            if len(c) < 36 or cv.contourArea(c) < 120:
                continue
            p = c[:, 0].astype(float)
            denominator = p @ inverse[2, :2] + inverse[2, 2]
            if (
                np.min(abs(denominator)) < 1e-8
                or np.min(denominator) * np.max(denominator) <= 0
            ):
                continue
            q = transform(p, inverse)
            span = np.ptp(q, axis=0)
            if min(span) < size[0] * 0.65 or max(span) > size[1] * 1.35:
                continue
            origin = q.mean(axis=0)
            q -= origin
            # Algebraic fit is only a search initialization.
            u = np.linalg.lstsq(
                np.c_[2 * q, np.ones(len(q))], (q * q).sum(axis=1), rcond=None
            )[0]
            center = origin + u[:2]
            r = np.linalg.norm(q - u[:2], axis=1)
            radius = np.median(r)
            if not size[0] * 0.4 <= radius <= size[1] * 0.6:
                continue
            if cv.pointPolygonTest(hull, tuple(center), False) < 0:
                continue
            score = np.quantile(abs(r - radius), 0.9) / radius
            if score > 0.20:
                continue
            proposals.append((score, center, radius))
            check(
                len(proposals) <= 1200,
                "Too many round targets, restrict diameter range",
            )
    selected = []
    for _, c, r in sorted(proposals, key=lambda p: p[0]):
        if any(
            np.linalg.norm(c - k) < 0.2 * r and abs(r - l) < 0.2 * r
            for k, l in selected
        ):
            continue
        selected.append((c, r))
        check(len(selected) <= 256, "Too many candidates, restrict diameter range")
        yield c, r


def blur_hypothesis(rim, offsets, gradient, shift, keep, scale, diameter):
    """First-order curvature bias for a locally Gaussian, single step edge.

    A locally convex boundary recedes by curvature times half the variance
    along its tangent. Isotropic blur lets us estimate that variance from
    the normal derivative. Keep this sensitivity separate from the fit.
    """
    a = np.roll(rim, 2, axis=0) - rim
    b = np.roll(rim, -2, axis=0) - rim
    twice_area = abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0])
    lengths = (
        np.linalg.norm(a, axis=1)
        * np.linalg.norm(b, axis=1)
        * np.linalg.norm(a - b, axis=1)
    )
    curvature = 2 * twice_area / np.maximum(lengths, 1e-9)
    dx = offsets - shift[:, None]
    weights = np.maximum(gradient - 1.0, 0) * (abs(dx) <= 5.5)
    variance = (weights * dx**2).sum(1) / np.maximum(weights.sum(1), 1e-9)
    normal_bias = curvature * variance / 2
    if np.max(curvature[keep] * np.sqrt(variance[keep])) > 0.25:
        return None
    # First-order LS radius correction with xy unchanged. Conservatively
    # report only the expected diameter effect, never apply it to the CAD.
    bias = np.average((normal_bias / scale)[keep], weights=scale[keep] ** 2)
    return float(diameter + 2 * bias)


def trace(gray, valid, center, radius, forward, inverse, size, hull):
    check(
        cv.pointPolygonTest(hull, tuple(center), True) >= radius,
        "Rim outside control hull",
    )
    theta = np.linspace(0, 2 * np.pi, 128, endpoint=False)
    unit = np.c_[np.cos(theta), np.sin(theta)]
    start = center + radius * unit
    uv = transform(start, forward)
    origin = transform(center[None], forward)[0]
    tangent = np.roll(uv, -1, axis=0) - np.roll(uv, 1, axis=0)
    normal = (
        np.c_[tangent[:, 1], -tangent[:, 0]] / np.linalg.norm(tangent, axis=1)[:, None]
    )
    normal *= np.sign(((uv - origin) * normal).sum(axis=1))[:, None]
    step = (transform(start + 0.01 * radius * unit, forward) - uv) / (0.01 * radius)
    # Local conversion from radial error in mm to image-normal error in pixels.
    scale = (normal * step).sum(axis=1)
    projected = radius * scale
    check(min(projected) >= 8, "Projected radius under 8 px")
    spread = min(9, min(projected) * 0.4)
    offsets = np.linspace(-spread, spread, 2 * int(np.ceil(4 * spread)) + 1)
    strip = uv[:, None, :] + normal[:, None, :] * offsets[None, :, None]
    depths = np.array([0.0, 0.2, 0.4, 0.6])
    inner = center + radius * depths[None, :, None] * unit[:, None, :]
    interior = transform(inner.reshape(-1, 2), forward).reshape(inner.shape)
    search = np.concatenate((strip, interior), axis=1).astype("f")
    check(
        cv.remap(valid, search, None, cv.INTER_LINEAR).min() == 255,
        "Rim near missing pixels",
    )
    values = cv.remap(gray, search, None, cv.INTER_LINEAR).astype(float)
    profiles = values[:, : -len(depths)]
    gradient = np.gradient(profiles, offsets, axis=1)
    i = gradient.argmax(axis=1)
    shift = offsets[i]
    contrast = profiles[:, -1] - profiles[:, 0]
    good = (
        (abs(shift) < spread - 1.2)
        & (gradient[np.arange(len(i)), i] > 8)
        & (contrast > 28)
    )
    # Discard concentric rings and transitions of the wrong polarity.
    good &= profiles[:, -1] - values[:, -len(depths) :].max(axis=1) > 0.55 * contrast
    good &= gradient.min(axis=1) > -0.3 * gradient.max(axis=1)
    check(good.mean() >= 0.9, "Weak, multiple or occluded edges")
    for _ in range(4):
        weights = np.maximum(gradient, 0) * np.exp(
            -0.5 * ((offsets - shift[:, None]) / 1.6) ** 2
        )
        shift = weights @ offsets / np.maximum(weights.sum(axis=1), 1e-9)
    edge = uv + shift[:, None] * normal
    xy = transform(edge, inverse)

    def residual(v):
        return (np.linalg.norm(xy - v[:2], axis=1) - v[2]) * scale

    model = least_squares(
        lambda v: residual(v)[good], np.r_[center, radius], loss="soft_l1", f_scale=0.35
    )
    keep = good & (np.abs(residual(model.x)) <= 1.0)
    check(
        keep.mean() >= 0.9 and min(np.mean(k) for k in np.split(keep, 8)) >= 0.7,
        "Incomplete circular coverage",
    )
    model = least_squares(lambda v: residual(v)[keep], model.x)
    err = residual(model.x)
    rms = float(np.sqrt(np.mean(err[keep] ** 2)))
    check(model.success and rms <= 0.4, "Excess circular residual")
    c = model.x[:2]
    r = model.x[2]
    check(size[0] <= 2 * r <= size[1], "Diameter outside search interval")
    check(cv.pointPolygonTest(hull, tuple(c), True) >= r, "Rim outside control hull")
    check(
        (np.linalg.norm(c - center) + abs(r - radius)) * max(scale) <= spread,
        "Excess fit shift",
    )
    xyerr = err / scale
    # Reject systematic two-lobed deviation, even with a low overall pixel RMS.
    oval = np.linalg.lstsq(
        np.c_[np.cos(2 * theta), np.sin(2 * theta)][keep], xyerr[keep], rcond=None
    )[0]
    check(
        np.linalg.norm(oval) <= max(0.008 * r, 0.16 / min(scale)),
        "Possible noncircular rim",
    )
    rim = transform(c + r * unit, forward)
    feature = {
        "gaussian_scenario_diameter_mm": blur_hypothesis(
            rim, offsets, gradient, shift, keep, scale, 2 * r
        ),
        "center_mm": c.tolist(),
        "diameter_mm": float(2 * r),
        "center_px": transform(c[None], forward)[0].tolist(),
        "edge_rms_px": rms,
        "edge_rms_mm": float(np.sqrt(np.mean(xyerr[keep] ** 2))),
        "support_fraction": float(keep.mean()),
        "samples": len(keep),
        "min_radius_px": float(min(projected)),
        "seed_center_mm": center.tolist(),
        "seed_diameter_mm": float(2 * radius),
    }
    return feature, rim, np.c_[edge, xy, err, keep]


def annotate(im, pixels, n, accepted, rejected):
    def pt(x):
        return tuple(np.rint(x).astype(int))

    def tag(at, text, color):
        pos = np.clip(
            np.rint(at), [0, 13], [max(0, im.shape[1] - 145), im.shape[0] - 2]
        ).astype(int)
        for width, tint in [(3, (0, 0, 0)), (1, color)]:
            cv.putText(
                im,
                text,
                tuple(pos),
                cv.FONT_HERSHEY_SIMPLEX,
                0.47,
                tint,
                width,
                cv.LINE_AA,
            )

    cv.polylines(
        im,
        [cv.convexHull(np.rint(pixels[:n]).astype(np.int32))],
        True,
        (0, 160, 255),
        1,
        cv.LINE_AA,
    )
    for i, p in enumerate(pixels):
        anchor = i < n
        color = (0, 185, 255) if anchor else (255, 110, 230)
        cv.drawMarker(
            im, pt(p), color, cv.MARKER_CROSS if anchor else cv.MARKER_DIAMOND, 12, 2
        )
        tag(p + [6, -4], f"A{i + 1}" if anchor else f"C{i - n + 1}", color)
    for item in rejected:
        cv.drawMarker(
            im, pt(item["center_px"]), (0, 0, 255), cv.MARKER_TILTED_CROSS, 12, 2
        )
    for feature, rim, edge in accepted:
        center = np.array(feature["center_px"])
        cv.polylines(
            im, [np.rint(rim).astype(np.int32)], True, (100, 245, 95), 2, cv.LINE_AA
        )
        for x, y, *_, kept in edge[::4]:
            cv.circle(im, pt([x, y]), 1, (250, 230, 50) if kept else (0, 0, 255), -1)
        cv.drawMarker(im, pt(center), (0, 255, 255), cv.MARKER_CROSS, 15, 2)
        tag(
            center + [8, 14],
            f"{feature['id']} D{feature['diameter_mm']:.2f} mm",
            (105, 255, 145),
        )


def target_controls(im, options):
    """Split by whole marker and geometry before inspecting any residuals."""
    from itertools import combinations

    from sensors10 import ORIGINS, markers

    check(
        options.get("print_verified") is True,
        "Verify both 100 mm bars and 24 mm markers on the Argoptes target first",
    )
    check(
        "anchors" not in options and "checks" not in options,
        "Select manual controls or printed target",
    )
    observed = markers(im)
    ids = sorted(observed)
    check(
        len(ids) >= 4, "Show at least four surrounding markers on the Argoptes target"
    )

    def score(held):
        corners = np.float32(
            [row[2:] for key in ids if key not in held for row in observed[key]]
        )
        area = cv.contourArea(cv.convexHull(corners))
        return area, np.linalg.norm(np.subtract(ORIGINS[held[0]], ORIGINS[held[-1]]))

    held = max(combinations(ids, 2 if len(ids) >= 6 else 1), key=score)
    check(score(held)[0] > 6500, "Insufficient area spanned by the target markers")
    return {
        "anchors": [row for i in ids if i not in held for row in observed[i]],
        "checks": [row for i in held for row in observed[i]],
        "used_ids": [i for i in ids if i not in held],
        "held_ids": list(held),
    }


def holes(options, out):
    check(len(options["views"]) == 1, "One planar image required")
    check(options.get("coplanar") is True, "Rims and controls must share a plane")
    size = np.asarray(options["diameter_mm"], float)
    check(
        size.shape == (2,) and np.isfinite(size).all() and 0 < size[0] < size[1] < 1e6,
        "Provide a positive diameter interval in mm",
    )
    polarity = options.get("polarity", "dark")
    check(polarity in ("dark", "light"), "Use dark or light interiors")
    im, k, d, correct = frame(options["views"][0])
    target = target_controls(im, options) if options.get("target") is True else None
    if target:
        options = {**options, **target}
    forward, inverse, hull, pixel, meta = calibration(options, correct)
    if target:
        meta["target_controls"] = target
    valid = np.full(im.shape[:2], 255, np.uint8)
    issues = [
        "Verify common face, independent scale and each ID. Printed circles, countersinks and bores can look alike. Depth unknown."
    ]
    if k is not None:
        im = cv.undistort(im, k, d)
        valid = cv.undistort(valid, k, d)
    else:
        issues.append("Lens uncorrected. Check for distortion near image edges.")
    gray = cv.GaussianBlur(cv.cvtColor(im, cv.COLOR_BGR2GRAY), (5, 5), 0.9)
    if polarity == "light":
        gray = 255 - gray
    detected = []
    rejected = []
    for c, r in seeds(gray, inverse, hull, size):
        if target and not (36 + r < c[0] < 174 - r and 50 + r < c[1] < 248 - r):
            continue
        try:
            candidate = trace(gray, valid, c, r, forward, inverse, size, hull)
        except ValueError as err:
            rejected.append(
                {
                    "center_px": transform(c[None], forward)[0].tolist(),
                    "reason": str(err),
                }
            )
        else:
            detected.append(candidate)
    accepted = []
    for i, entry in enumerate(detected):
        f = entry[0]
        p = np.asarray(f["center_mm"])
        if any(
            i != j
            and np.linalg.norm(p - g["center_mm"])
            < (g["diameter_mm"] + f["diameter_mm"]) / 2
            for j, (g, *_) in enumerate(detected)
        ):
            rejected.append({"center_px": f["center_px"], "reason": "Overlapping rims"})
        else:
            accepted.append(entry)
    accepted.sort(key=lambda v: tuple(reversed(v[0]["center_mm"])))
    path = out / "holes.csv"
    with (
        path.open("w", newline="", encoding="utf8") as target,
        (out / "edges.csv").open("w", newline="", encoding="utf8") as evidence,
    ):
        table = csv.writer(target)
        table.writerow(
            [
                "id",
                "x_mm",
                "y_mm",
                "diameter_mm",
                "u_px",
                "v_px",
                "edge_rms_px",
                "edge_rms_mm",
                "support_fraction",
            ]
        )
        edge = csv.writer(evidence)
        edge.writerow(["id", "u_px", "v_px", "x_mm", "y_mm", "residual_px", "used"])
        for i, (f, _, data) in enumerate(accepted, 1):
            f["id"] = f"H{i}"
            table.writerow(
                [
                    f["id"],
                    *f["center_mm"],
                    f["diameter_mm"],
                    *f["center_px"],
                    f["edge_rms_px"],
                    f["edge_rms_mm"],
                    f["support_fraction"],
                ]
            )
            edge.writerows([[f["id"], *v] for v in data])
    annotate(im, pixel, len(options["anchors"]), accepted, rejected)
    overlay = save(out, "map1.png", im)
    if not accepted:
        issues.append(
            "No usable rims. Check polarity, diameter range, lighting and control hull."
        )
    return {
        "status": "review",
        "scope": "checked_plane_only",
        "frame": "Undistorted pixels" if k is not None else "Decoded image pixels",
        "features": [entry[0] for entry in accepted],
        "rejected": rejected,
        "csv": str(path),
        "map": overlay,
        "issues": issues,
        "blur_note": "Gaussian scenario only. The corresponding diameter assumes an isotropic linear edge response. It is never used for primary geometry.",
        "output_sha256": hashes(out),
        **meta,
    }
