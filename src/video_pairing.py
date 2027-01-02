"""Rank inspectable pairs from two verified receipts. Never resolves identity."""

import math
from itertools import product
from pathlib import Path

import cv2 as cv
import numpy as np

from video_history import needs_review, read


def _bits(mask):
    return int.from_bytes(np.packbits(mask).tobytes(), "little")


def _shape(sample, variants):
    """Uniform-scale image alignment. Preserve foreshortening and aspect ratio."""
    p = np.asarray(sample["polygon"], "f")
    if len(p) < 3 or not np.isfinite(p).all():
        return None
    w, h = sorted(cv.minAreaRect(p)[1])
    if w < 4 or h < 24 or cv.contourArea(p) < 64:
        return None
    masks = []
    # Either the outline or its convex hull may be fragmented by grid texture.
    # Use both sets of principal directions. Resolve the 180-degree ambiguity
    # by explicitly checking both signs, keeping reflections distinguishable.
    for support in (p, cv.convexHull(p)):
        m = cv.moments(support)
        theta = 0.5 * math.atan2(2 * m["mu11"], m["mu20"] - m["mu02"])
        c, s = math.cos(theta), math.sin(theta)
        xy = p @ [[c, -s], [s, c]]
        extent = np.ptp(xy, axis=0)
        pts = np.rint(
            (xy - xy.min(0) - extent / 2) * (120 / extent.max()) + 63.5
        ).astype("i")
        mask = cv.fillPoly(np.zeros((128, 128), "uint8"), [pts], 1)
        hull = cv.fillConvexPoly(np.zeros_like(mask), cv.convexHull(pts), 1)
        for sy, sx in [(1, 1), (-1, -1), (1, -1), (-1, 1)] if variants else [(1, 1)]:
            masks.append((_bits(mask[::sy, ::sx]), _bits(hull[::sy, ::sx]), sx != sy))
    return math.log(h / w), masks


def _iou(a, b):
    return (a & b).bit_count() / max(1, (a | b).bit_count())


def _alignment(left, right):
    best = [(-1, 0, 0), (-1, 0, 0)]
    for (m, h, _), (n, k, mirror) in product(left[1], right[1]):
        raw, envelope = _iou(m, n), _iou(h, k)
        # Favor observed pixels over filling holes and missing silhouette edges.
        best[mirror] = max(best[mirror], (0.65 * raw + 0.35 * envelope, raw, envelope))
    flip = best[1] > best[0]
    return *best[flip], flip, abs(best[1][0] - best[0][0])


def _pool(root, report, options, side):
    root = Path(root).resolve()
    wanted = options.get(side + "_product")
    frame = options.get(side + "_frame")
    if wanted is not None and not any(p["id"] == wanted for p in report["products"]):
        raise ValueError("Unknown " + side + " product")
    if frame is not None and (
        type(frame) is not int or not 0 <= frame < report["frames"]
    ):
        raise ValueError("Invalid " + side + " frame")
    views = {}
    details = []
    appearances = {}
    for p in report["products"]:
        if wanted is not None and wanted != p["id"]:
            continue
        for a in p["appearances"]:
            if frame is not None and not a["first"] <= frame <= a["last"]:
                continue
            appearances[p["id"], a["id"]] = a
            path = (root / a["geometry"]).resolve()
            if not path.is_relative_to(root):
                raise ValueError("Invalid geometry reference")
            g = read(path)
            samples = {s["frame"]: s for s in g["samples"]}
            # Visibility only. Do not inspect dimensions, scales, measured
            # angles, labels, or physical tolerances when selecting candidates.
            rings = {
                m["frame"]
                for m in g["measurements"]
                if m["feature"].startswith("ring_")
            }
            for view in a["views"]:
                i = view["frame"]
                if frame is not None and frame != i:
                    continue
                sample = samples.get(i)
                shape = _shape(sample, side == "right") if sample else None
                if not shape:
                    continue
                flags = []
                if sample.get("hand_near") or view.get("hand"):
                    flags.append("HAND_NEAR")
                if sample.get("clipped") or view.get("clipped"):
                    flags.append("CLIPPED")
                if needs_review(a) or sample.get("identity_review"):
                    flags.append("IDENTITY_REVIEW")
                ref = {
                    "product": p["id"],
                    "appearance": a["id"],
                    "frame": i,
                    "time_s": view["time_s"],
                    "original": view["original"],
                    "overlay": view["overlay"],
                    "ring_visible": i in rings,
                }
                views[a["id"], i] = ref, shape, flags
    for idx, d in enumerate(report.get("details", [])):
        a = appearances.get((d["product"], d["appearance"]))
        if not a or not a["first"] <= d["frame"] <= a["last"]:
            continue
        if frame is not None and frame != d["frame"]:
            continue
        view = views.get((d["appearance"], d["frame"]))
        ref = {
            k: d[k]
            for k in ("product", "appearance", "frame", "time_s", "original", "overlay")
        }
        ref["detail_index"] = idx
        ref["ring_visible"] = view[0]["ring_visible"] if view else None
        flags = list(view[2]) if view else ["NO_SILHOUETTE"]
        if not view and needs_review(a):
            flags.append("IDENTITY_REVIEW")
        details.append((ref, view[1] if view else None, flags))
    return list(views.values()), details


def _pairs(left, right, kind):
    candidates = []
    for (lref, a, f), (rref, b, g) in product(left, right):
        flags = set(f + g)
        base = math.inf
        raw = env = score = 0.0
        flip = False
        if a and b:
            base = abs(a[0] - b[0])
            score, raw, env, flip, margin = _alignment(a, b)
            if margin < 0.035:
                flags.add("ORIENTATION_AMBIGUOUS")
            if flip:
                flags.add("REFLECTION")
            if lref["ring_visible"] != rref["ring_visible"]:
                flags.add("RING_VISIBILITY_DIFFERS")
                score *= 0.80
            if "HAND_NEAR" in flags:
                score *= 0.86
            if "CLIPPED" in flags:
                score *= 0.72
        if raw < 0.5:
            flags.add("WEAK_OVERLAP")
        if kind == "detail":
            flags.add("MANUAL_REGIONS")
        candidates.append(
            (
                base,
                {
                    "left": lref.copy(),
                    "right": rref.copy(),
                    "kind": kind,
                    "score": round(score, 6),
                    "iou": round(raw, 6),
                    "hull_iou": round(env, 6),
                    "reflection": flip,
                    "flags": sorted(flags),
                    "basis": "whole_silhouette"
                    if kind == "silhouette"
                    else "manual_regions_with_whole_view_context",
                },
            )
        )
    for i, (base, row) in enumerate(sorted(candidates, key=lambda x: x[0]), 1):
        row["baseline_rank"] = i if math.isfinite(base) else None
    rows = [row for _, row in candidates]
    rows.sort(key=lambda r: -r["score"])
    for i, row in enumerate(rows, 1):
        row["rank"] = i
    return rows


def rank(left_root, left_report, right_root, right_report, options=None):
    """Call after receipt verification. Ranks and aspect-only baselines are per kind."""
    options = options or {}
    limit = options.get("limit", 12)
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Use a comparison limit from 1 to 100")
    left, ld = _pool(left_root, left_report, options, "left")
    right, rd = _pool(right_root, right_report, options, "right")
    if len(left) * len(right) > 50000:
        raise ValueError("Select products or frames before comparing this many views")
    whole = _pairs(left, right, "silhouette")
    regions = _pairs(ld, rd, "detail")
    # Preserve a separate route to manually selected detail regions even if
    # their enclosing outlines are fragmented. Never imply their axes match.
    reserve = min(len(regions), limit // 3 if limit >= 3 else max(0, limit - 1))
    rows = whole[: limit - reserve]
    rows.extend(regions[: limit - len(rows)])
    warnings = ["IDENTITY_UNCONFIRMED", "POSE_AND_STATE_UNCONFIRMED", "DIAGNOSTIC_ONLY"]
    if not whole:
        warnings.append("NO_SILHOUETTE_PAIRS")
    elif all("WEAK_OVERLAP" in p["flags"] for p in whole):
        warnings.append("NO_STRONG_OVERLAP")
    return {
        "scope": "image_only",
        "pairs": rows,
        "compared": len(whole),
        "detail_compared": len(regions),
        "warnings": warnings,
        "cad_write": False,
        "conditional_observations": [],
        "identity_verified": False,
        "same_state_verified": False,
        "independent_physical_validation": False,
    }
