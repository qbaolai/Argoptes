"""Hypotheses from pairs of visible straight edges in one image."""

from itertools import combinations

import cv2 as cv
import numpy as np

from video_metric import image_to_plane


def _norm(x):
    return np.linalg.norm(x, axis=-1)


def _unit(x):
    return x / _norm(x)


def _normal(v):
    return np.array([-v[1], v[0]])


def _angle(a, b):
    return float(np.rad2deg(np.arccos(np.clip(abs(a @ b), 0.0, 1.0))))


def _board_ink(points, calibration):
    if not calibration:
        return False
    # Printed boundaries and marker interiors can look like paired rails.
    try:
        xy = image_to_plane(calibration, points)
    except ValueError:
        return True
    square = calibration.get("square_mm", 24.0)
    marker = calibration.get("marker_mm", 16.0)
    cell = np.floor(xy / square)
    r = abs(xy - (cell + 0.5) * square)
    if np.any(np.quantile(square * 0.5 - r, 0.9, axis=0) < 0.035 * square):
        return True
    return bool(np.all(cell == cell[0]) and np.all(r < 0.5 * marker + 0.025 * square))


def _inside(mask, p):
    x, y = np.rint(p).astype(int).T
    return mask[y.clip(0, len(mask) - 1), x.clip(0, mask.shape[1] - 1)] > 0


def _runs(gray, mask, origin, scale, calibration):
    span = max(gray.shape)
    detected = cv.createLineSegmentDetector(cv.LSD_REFINE_STD).detect(gray)[0]
    if detected is None:
        return []
    runs = []
    for a, b in detected.reshape(-1, 2, 2):
        if _norm(b - a) < max(14, span * 0.036):
            continue
        points = np.linspace(a, b, 41)
        visible = _inside(mask, points)
        switches = np.flatnonzero(np.diff(np.r_[False, visible, False])).reshape(-1, 2)
        if len(switches) == 0:
            continue
        start, end = max(switches, key=lambda t: t[1] - t[0])
        p = points[[start, end - 1]]
        if _norm(p[1] - p[0]) < max(14, span * 0.036):
            continue
        native = (points[start:end] + 0.5) * scale - 0.5 + origin
        if not _board_ink(native, calibration):
            runs.append(p.astype(float))
    return sorted(runs, key=lambda p: -_norm(p[1] - p[0]))[:100]


def _join(runs, span):
    """Join aligned fragments across short highlights, retaining the measured edges."""
    result = []
    while runs:
        seed = runs.pop(0)
        d = _unit(seed[1] - seed[0])
        blocks = [seed]
        lo, hi = np.sort(seed @ d)
        for p in runs:
            if _angle(d, _unit(p[1] - p[0])) > 3:
                continue
            if abs((p - seed[0]) @ _normal(d)).max() > max(2, 0.0027 * span):
                continue
            a, b = np.sort(p @ d)
            if a > hi + 0.12 * span or b < lo - 0.12 * span:
                continue
            blocks.append(p)
            lo, hi = min(a, lo), max(b, hi)
        used = {id(p) for p in blocks}
        runs = [p for p in runs if id(p) not in used]
        q = np.vstack(blocks)
        center = q.mean(0)
        axis = np.linalg.svd(q - center, full_matrices=False)[2][0]
        ends = (q - center) @ axis
        if np.ptp(ends) >= max(20, 0.08 * span):
            result.append(
                (axis, center + np.array([[ends.min()], [ends.max()]]) * axis, blocks)
            )
    # Link disjoint fragments where a bright highlight bends one edge slightly.
    merged = []
    for axis, p, blocks in result:
        for j, (v, q, parts) in enumerate(merged):
            if _angle(axis, v) > 2:
                continue
            d = _unit(axis + np.sign(axis @ v) * v)
            left, right = np.sort(p @ d), np.sort(q @ d)
            gap = max(left[0], right[0]) - min(left[1], right[1])
            if not -0.04 * span <= gap <= 0.16 * span:
                continue
            if abs((q.mean(0) - p.mean(0)) @ _normal(d)) > 0.009 * span:
                continue
            pts = np.vstack((p, q))
            center = pts.mean(0)
            v = np.linalg.svd(pts - center, full_matrices=False)[2][0]
            ends = (pts - center) @ v
            merged[j] = (
                v,
                center + np.array([[ends.min()], [ends.max()]]) * v,
                parts + blocks,
            )
            break
        else:
            merged.append((axis, p, blocks))
    return merged


def _pair(first, second, mask):
    u, a, _ = first
    v, b, _ = second
    delta = _angle(u, v)
    if delta > 4.5:
        return None
    d = _unit(u + np.sign(u @ v) * v)
    if d[0] < 0:
        d = -d
    n = _normal(d)
    left, right = np.sort(a @ d), np.sort(b @ d)
    lo, hi = max(left[0], right[0]), min(left[1], right[1])
    length = hi - lo
    if length < max(
        16, 0.075 * max(mask.shape), 0.35 * min(np.ptp(left), np.ptp(right))
    ):
        return None
    offsets = np.array([a.mean(0) @ n, b.mean(0) @ n])
    width = abs(offsets[1] - offsets[0])
    if not max(1.9, 0.0018 * max(mask.shape)) < width < 0.29 * length:
        return None
    line = (
        np.outer([min(left[0], right[0]), max(left[1], right[1])], d)
        + offsets.mean() * n
    )
    if _inside(mask, np.linspace(*line, 21)).mean() < 0.90:
        line = np.outer([lo, hi], d) + offsets.mean() * n
    if _inside(mask, np.linspace(*line, 21)).mean() < 0.90:
        return None
    score = length * (1 - delta / 12) * min(1.0, width / 6)
    return score, d, line, width, delta


def _axes(runs, mask):
    candidates = []
    for a, b in combinations(_join(runs, max(mask.shape)), 2):
        pair = _pair(a, b, mask)
        if pair is not None:
            candidates.append((*pair, [a, b]))
    found = []
    used = set()
    for _, d, line, width, delta, edges in sorted(candidates, key=lambda c: -c[0]):
        if any(id(edge) in used for edge in edges):
            continue
        if any(
            _angle(d, v) < 7
            and abs((line.mean(0) - p.mean(0)) @ _normal(v))
            < max(width, w, 0.04 * max(mask.shape))
            for v, p, w, _, _ in found
        ):
            continue
        found.append((d, line, width, delta, edges))
        used.update(id(edge) for edge in edges)
        if len(found) == 5:
            break
    return found


def _intersections(lines, poly, span):
    out = []
    for i, j in combinations(range(len(lines)), 2):
        a, b = lines[i], lines[j]
        u, v = (_unit(p[1] - p[0]) for p in (a, b))
        deg = _angle(u, v)
        if deg < 10:
            continue
        t = np.linalg.solve(np.column_stack([u, -v]), b[0] - a[0])
        point = a[0] + u * t[0]
        extrapolated = cv.pointPolygonTest(poly, tuple(point), True) < 0
        gaps = [float(_norm(p - point).min()) for p in (a, b)]
        if any(
            gap
            > min(
                0.40 * _norm(p[1] - p[0]), max(0.14 * span, 0.30 * _norm(p[1] - p[0]))
            )
            for gap, p in zip(gaps, (a, b))
        ):
            continue
        out.append(
            {
                "i": i,
                "j": j,
                "angle_deg": deg,
                "intersection_px": None if extrapolated else point.tolist(),
                "endpoint_gaps_px": gaps,
                "outside_roi": extrapolated,
            }
        )
    return out


def axes(sample):
    """Return native-pixel image directions, without claiming a physical pivot."""
    result = {
        "status": "insufficient",
        "scope": "image_only",
        "segments": [],
        "angles": [],
        "warnings": ["IMAGE_AXES_ONLY", "PIVOT_UNVERIFIED"],
    }
    # A cropped search can hide every marker but leave long printed
    # edges. Respect evidence of a board in the full image.
    if sample.get("grid") and not sample.get("calibration"):
        result["warnings"].append("UNREGISTERED_GRID")
        return result
    image = sample["image"]
    poly = np.asarray(sample["polygon"], "f")
    if len(poly) < 3 or cv.contourArea(poly) < 100:
        return result
    x, y, w, h = cv.boundingRect(poly)
    if min(w, h) < 8 or max(w, h) < 36:
        return result
    pad = max(6, int(0.01 * max(w, h)))
    origin = np.array([max(0, x - pad), max(0, y - pad)])
    crop = image[origin[1] : y + h + pad, origin[0] : x + w + pad]
    if not crop.size:
        return result
    gray = cv.cvtColor(crop, cv.COLOR_BGR2GRAY)
    ratio = min(1.0, 1200 / max(gray.shape))
    if ratio < 1:
        gray = cv.resize(gray, None, fx=ratio, fy=ratio, interpolation=cv.INTER_AREA)
    if not sample.get("calibration") and sample.get("markers") != 0:
        ar = cv.aruco
        detector = ar.ArucoDetector(ar.getPredefinedDictionary(ar.DICT_4X4_50))
        if len(detector.detectMarkers(gray)[0]) >= 2:
            result["warnings"].append("UNREGISTERED_GRID")
            return result
    scale = np.array(crop.shape[1::-1]) / gray.shape[::-1]
    mask = np.zeros_like(gray)
    roi = np.rint((poly - origin + 0.5) / scale - 0.5).astype("i")
    cv.fillPoly(mask, [roi], 1)
    r = max(2, round(0.003 * max(gray.shape)))
    mask = cv.dilate(mask, np.ones((2 * r + 1, 2 * r + 1), "uint8"))
    runs = _runs(gray, mask, origin, scale, sample.get("calibration"))
    lines = []
    for d, p, width, delta, edges in _axes(runs, mask):
        q = (p + 0.5) * scale - 0.5 + origin
        actual = q[1] - q[0]
        support = [
            ((np.asarray(edge[2]) + 0.5) * scale - 0.5 + origin).tolist()
            for edge in edges
        ]
        result["segments"].append(
            {
                "a": q[0].tolist(),
                "b": q[1].tolist(),
                "length_px": float(_norm(actual)),
                "angle_deg": float(np.rad2deg(np.arctan2(actual[1], actual[0])) % 180),
                "separation_px": float(width * _norm(scale * _normal(d))),
                "direction_difference_deg": delta,
                "support_px": support,
            }
        )
        lines.append(q)
    if lines:
        result["status"] = "hypothesis"
        result["angles"] = _intersections(lines, poly, max(w, h))
    return result
