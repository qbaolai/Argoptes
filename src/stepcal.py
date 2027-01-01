"""Infer overhead magnification from a two-level standard and measure a supported circular barrel."""

import csv

import cv2 as cv
import numpy as np

from eyes10 import check, frame, points, save
from rangefit import hashes, label


def diameter(H, f, u, v):
    # Two oriented tangent lines bound a circle tangent to the support. Their
    # normals have lengths hypot(1,slope). This also handles off-centre parts.
    a, b = u / f, v / f
    return 2 * H * (b - a) / (np.hypot(1, a) + np.hypot(1, b) + (b - a))


def stepcal(o, out):
    check(
        len(o["views"]) == 1
        and all(
            o.get(k) is True
            for k in (
                "frontoparallel",
                "supported",
                "circular",
                "undistorted",
                "square_pixels",
            )
        ),
        "Confirm one undistorted frontoparallel square-pixel image of a circular cylinder touching the support",
    )
    im, k, _, correct = frame(o["views"][0])
    check(
        k is None, "Use undistorted native pixels, without an additional camera profile"
    )
    h, w = im.shape[:2]
    center = np.asarray(o.get("principal_px", [(w - 1) / 2, (h - 1) / 2]), float)
    check(
        center.shape == (2,) and np.all(center >= 0) and np.all(center < [w, h]),
        "Invalid principal point",
    )
    sigma = float(o.get("sd_px", 0.5))
    limit = float(o.get("limit_mm", 0.5))
    z_sd = float(o.get("step_sd_mm", 0.1))
    check(
        0 < sigma < 20 and 0 < limit <= 10 and 0 < z_sd <= 10,
        "Check point, height and screening uncertainties",
    )
    check(
        len(o["levels"]) == 2 and 1 <= len(o["checks"]) <= 16,
        "Use two levels and a separate check scale",
    )
    lower, upper = o["levels"]
    z0, z1 = (float(t["z_mm"]) for t in (lower, upper))
    check(
        0 <= z0 < z1 < 10000,
        "Heights refer to the physical graduations above the support",
    )
    endpoints = []
    records = []
    flags = []

    def observation(item, z, role):
        m = float(item["mm"])
        check(0 < m < 1e5 and 0 <= z < 1e4, "Invalid reference dimensions")
        p = correct([item["a"], item["b"]])
        delta = p[1] - p[0]
        size = np.linalg.norm(delta)
        check(
            size >= 40
            and all(np.min(np.linalg.norm(p - q, axis=1)) > 1.5 for q in endpoints),
            "Use distinct endpoints on segments at least 40 pixels long",
        )
        endpoints.extend(p)
        color = (
            (220, 115, 255)
            if role == "check"
            else ((18, 160, 255) if role == "lower" else (250, 220, 45))
        )
        a, b = np.rint(p).astype("i")
        cv.line(im, a, b, color, 2, cv.LINE_AA)
        cv.putText(
            im,
            f"{role} {m:g} mm",
            tuple(((a + b) // 2 + [2, -6]).astype(int)),
            0,
            0.5,
            color,
            2,
            cv.LINE_AA,
        )
        records.append(
            {"role": role, "z_mm": z, "reference_mm": m, "pixels": float(size)}
        )
        return delta / size, size, m

    scale = []
    for level, z, role in [(lower, z0, "lower"), (upper, z1, "upper")]:
        refs = level["references"]
        check(
            2 <= len(refs) <= 16,
            "Provide 2-16 scale bars in different directions per level",
        )
        vectors, sizes, mm = map(
            np.asarray, zip(*(observation(ref, z, role) for ref in refs))
        )
        check(
            np.min(np.abs(vectors @ vectors.T)) < 0.87,
            "Include a cross-axis scale on each level",
        )
        # Least squares in sensor pixels with equal endpoint variance.
        s = float(sizes @ mm / (mm @ mm))
        se = float(np.sqrt(2) * sigma / np.linalg.norm(mm))
        scale.append((s, se))
        if max(abs(sizes - s * mm)) > max(4 * sigma, 1.2):
            flags.append("INCONSISTENT_LEVEL")
    for ref in o["checks"]:
        z = float(ref["z_mm"])
        check(z0 < z < z1, "Independent check at an intermediate elevation required")
        observation(ref, z, "check")
    (s0, se0), (s1, se1) = scale
    # 1/s = (H-z)/f. Test inverse slope before inversion.
    gap = 1 / s0 - 1 / s1
    if gap <= 6 * np.hypot(se0 / s0**2, se1 / s1**2) or z1 - z0 <= 6 * z_sd:
        flags.append("WEAK_HEIGHT_SIGNAL")
    if gap > 0:
        f = (z1 - z0) / gap
        H = z0 + f / s0
        if not (0.15 * max(w, h) <= f <= 10 * max(w, h)):
            flags.append("UNLIKELY_FOCAL_LENGTH")
        for row in records:
            err = row["pixels"] * (H - row["z_mm"]) / f - row["reference_mm"]
            row["error_mm"] = float(err)
            if abs(err) > limit:
                flags.append("REFERENCE_MISMATCH")
    check(len(o["sides"]) == 2, "Trace two straight barrel silhouettes")
    sides = [correct(points(p, 4, 2)) for p in o["sides"]]
    axes = []
    for p in sides:
        check(
            len(p) <= 256 and len(np.unique(p, axis=0)) == len(p),
            "Use 4-256 distinct side points",
        )
        _, s, v = np.linalg.svd(p - p.mean(0), full_matrices=False)
        check(s[0] > 40, "Side span too short")
        axes.append(v[0])
    if abs(axes[0] @ axes[1]) < np.cos(np.deg2rad(1.5)):
        flags.append("NONPARALLEL_SIDES")
    axis = axes[0] + np.sign(axes[0] @ axes[1]) * axes[1]
    axis /= np.linalg.norm(axis)
    normal = np.array([-axis[1], axis[0]])
    loc = []
    spans = []
    for p in sides:
        a = (p - center) @ axis
        b = (p - center) @ normal
        loc.append(float(b.mean()))
        spans.append((a.min(), a.max()))
        if abs(b - b.mean()).max() > max(1.5, 3 * sigma):
            flags.append("SIDE_RESIDUAL")
        for point in p:
            cv.circle(im, tuple(np.rint(point).astype(int)), 3, (120, 255, 80), -1)
    start, stop = max(s[0] for s in spans), min(s[1] for s in spans)
    check(stop - start >= 30, "Need overlapping straight portions")
    u, v = sorted(loc)
    check(v - u > 20, "Need distinct side edges")
    ends = center + axis * (start + stop) / 2 + np.outer([u, v], normal)
    cv.line(im, *np.rint(ends).astype("i"), (25, 245, 240), 2, cv.LINE_AA)
    with (out / "levels.csv").open("w", newline="", encoding="utf8") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=["role", "z_mm", "reference_mm", "pixels", "error_mm"]
        )
        writer.writeheader()
        writer.writerows(records)
    result = {
        "status": "review",
        "estimate": None,
        "levels": records,
        "scale_px_per_mm": [s0, s1],
        "issues": [
            "Conditional on undistorted native pixels, parallel support, correct principal point and independent reference lengths. Simulated noise excludes systematic bias."
        ],
    }
    if not flags:
        d = diameter(H, f, u, v)
        # Perturb both measurements, step height, and whole side locations.
        # A side offset is shared by all its points, not divided by sample count.
        e = np.random.default_rng(17001).standard_normal((5, 1024))
        x, y = s0 + e[0] * se0, s1 + e[1] * se1
        valid = (x > 0) & (y > x) & (z1 - z0 + z_sd * e[2] > 0)
        if valid.sum() < 1014 or not (0 < d < H):
            flags.append("UNSTABLE_FIT")
        else:
            fx = (z1 - z0 + z_sd * e[2, valid]) / (1 / x[valid] - 1 / y[valid])
            heights = z0 + fx / x[valid]
            ds = diameter(heights, fx, u + sigma * e[3, valid], v + sigma * e[4, valid])
            width = float(np.quantile(abs(ds - d), 0.95))
            result["conditional_p95_shift_mm"] = width
            checks = [row for row in records if row["role"] == "check"]
            # A silhouette touches *above* or *below* the axis for an off-centre part.
            tangent_z = 0.5 * d * (1 + np.array([-u, v]) / np.hypot(f, [u, v]))
            result["tangent_heights_mm"] = tangent_z.tolist()
            # Drop one level in turn. A short step or a poorly placed check
            # can hide a scale error with a small residual at the check itself.
            alternatives = []
            for row in checks:
                z = row["z_mm"]
                inv = row["reference_mm"] / row["pixels"]
                for level_z, s in ((z0, s0), (z1, s1)):
                    slope = (1 / s - inv) / (z - level_z)
                    if slope <= 0:
                        flags.append("CHECK_SLOPE")
                        continue
                    focal = 1 / slope
                    height = level_z + focal / s
                    alternatives.append(abs(float(diameter(height, focal, u, v)) - d))
            shift = max(alternatives, default=0.0)
            result["cross_check_shift_mm"] = shift
            if max(row["reference_mm"] for row in checks) < d:
                flags.append("SHORT_HEIGHT_CHECK")
            elif min(tangent_z) < z0 or max(tangent_z) > z1:
                flags.append("OUTSIDE_HEIGHT_RANGE")
            elif shift > limit:
                flags.append("CHECK_TRANSFER_UNSTABLE")
            elif any(
                abs(row["error_mm"]) * d / row["reference_mm"] > limit for row in checks
            ):
                flags.append("TRANSFER_MISMATCH")
            elif width > limit or np.any((ds <= 0) | (ds >= heights)):
                flags.append("UNSTABLE_FIT")
            elif not flags:
                result["estimate"] = {
                    "diameter_mm": float(d),
                    "support_mm": float(H),
                    "focal_px": float(f),
                    "uncorrected_width_mm": (v - u) / s0,
                }
    result["issues"].extend(dict.fromkeys(flags))
    result["reason"] = flags[0] if flags else "MODEL_DEPENDENT"
    result["next_action"] = (
        "Use a larger verified height step, check the support and recapture normal to the face."
        if flags
        else "Verify the straight body diameter with a separate instrument."
    )
    if "SHORT_HEIGHT_CHECK" in flags:
        result["next_action"] = (
            "Use an independent intermediate check at least as long as the barrel diameter."
        )
    msg = (
        "REVIEW | " + result["reason"]
        if flags
        else f"Conditional D {d:.3f} mm | inferred H {H:.1f} mm | check independently"
    )
    label(im, msg)
    result["map"] = save(out, "map1.png", im)
    result["output_sha256"] = hashes(out)
    return result
