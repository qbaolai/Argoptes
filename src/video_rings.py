"""Paired ellipse observations on the visible rim of an item. No diameter inference."""

import cv2 as cv
import numpy as np

from video_metric import image_to_plane, plane_to_image

_t = np.arange(128) * (np.pi / 64)
_DIR = np.stack((np.cos(_t), np.sin(_t)), axis=1)


def _ellipse(points):
    # Local columns are minor and major radius vectors.
    center, diameters, deg = cv.fitEllipse(
        np.asarray(points, np.float32).reshape(-1, 2)
    )
    t = np.deg2rad(deg)
    c, s = np.cos(t), np.sin(t)
    return np.array(center), np.array([[c, -s], [s, c]]) * (np.array(diameters) * 0.5)


def _radii(shape):
    return np.linalg.norm(shape, axis=0)


def _seeds(gray, poly):
    """Propose ellipses from overlapping edge arcs, including broken chrome edges."""
    k = min(1.0, 840 / max(gray.shape))
    small = cv.resize(gray, None, fx=k, fy=k, interpolation=cv.INTER_AREA)
    edges = cv.Canny(cv.GaussianBlur(small, (5, 5), 1), 20, 58, L2gradient=True)
    distance = cv.distanceTransform(255 - edges, cv.DIST_L2, 3)
    contours, _ = cv.findContours(edges, cv.RETR_LIST, cv.CHAIN_APPROX_NONE)
    span = max(small.shape)
    candidates = []
    for c in sorted(contours, key=len, reverse=True)[:60]:
        if len(c) < max(30, span * 0.08):
            break
        runs = [c]
        for length in (int(span * 0.19), int(span * 0.36), int(span * 0.65)):
            if length >= 20 and len(c) > length:
                runs.extend(
                    c[i : i + length]
                    for i in range(0, len(c) - length + 1, max(1, length // 3))
                )
        for arc in runs:
            center, M = _ellipse(arc)
            r, R = _radii(M)
            if not (
                max(9, 0.045 * span) < R < 0.58 * span and 0.56 * R < r <= R + 1e-4
            ):
                continue
            edge = center + _DIR @ M.T
            x, y = np.rint(edge).astype(int).T
            if (
                min(x) < 0
                or min(y) < 0
                or max(x) >= distance.shape[1]
                or max(y) >= distance.shape[0]
            ):
                continue
            if cv.pointPolygonTest(poly, tuple(center / k), True) < -0.4 * r / k:
                continue
            d = distance[y, x]
            score = float(np.mean(d < max(1.8, 0.026 * R)) + 0.4 * np.mean(d < 1.15))
            if score > 0.50:
                candidates.append((score, (center + 0.5) / k - 0.5, M / k))
    selected = []
    for _, c, M in sorted(candidates, key=lambda t: -t[0]):
        r, R = _radii(M)
        if any(
            np.linalg.norm(c - prev) < 0.055 * R
            and np.linalg.norm(_radii(M) - _radii(S)) < 0.08 * R
            for prev, S in selected
        ):
            continue
        selected.append((c, M))
        if len(selected) >= 14:
            break
    return selected


def _profiles(field, c, M, distance):
    """Seek genuine Canny pixels with gradients normal to the candidate rim."""
    offset = _DIR @ M.T
    normal = _DIR @ (M / (_radii(M) ** 2)).T
    normal /= np.linalg.norm(normal, axis=1)[:, None]
    x, y = (
        (c + offset[:, None] + normal[:, None] * distance[None, :, None])
        .astype("f")
        .transpose(2, 0, 1)
    )
    sampled = cv.remap(field, x, y, cv.INTER_NEAREST)
    good = abs(np.sum(sampled * normal[:, None], axis=2)) > 0.88
    return x, y, good


def _follow(field, c, M):
    """Search normal to the fitted ellipse with progressively narrower support bands."""
    for width in (0.055, 0.032, 0.019, 0.014):
        R = max(_radii(M))
        radius = max(1.55, width * R)
        steps = np.arange(-round(radius * 2), round(radius * 2) + 1) * 0.5
        x, y, good = _profiles(field, c, M, steps)
        ok = np.any(good, axis=1)
        if ok.sum() < 68:
            return None
        which = np.argmin(np.where(good, abs(steps), np.inf), axis=1)
        points = np.rint(np.stack((x, y), axis=2)[np.arange(len(ok)), which][ok])
        C, S = _ellipse(points)
        r2, R2 = _radii(S)
        if not (
            0.55 * R2 <= r2
            and 0.89 * R < R2 < 1.11 * R
            and np.linalg.norm(c - C) < 0.1 * R
        ):
            return None
        c, M = C, S
    occupied = np.flatnonzero(ok)
    gap = max(np.diff(np.r_[occupied, occupied[0] + len(ok)]))
    if ok.mean() < 0.64 or gap > len(ok) * 0.32:
        return None
    return c, M, float(ok.mean()), points


def _find(gray, poly):
    seeds = _seeds(gray, poly)
    if not seeds:
        return None
    blur = cv.GaussianBlur(gray, (5, 5), 1)
    field = np.stack([cv.Sobel(blur, cv.CV_32F, i, 1 - i) for i in (1, 0)], axis=2)
    field /= np.maximum(1.0, np.linalg.norm(field, axis=2))[:, :, None]
    field[cv.Canny(blur, 20, 60, L2gradient=True) == 0] = 0
    found = []
    for c, M in seeds:
        for k in (1.0, 0.9, 1.10, 0.83, 1.20, 0.75, 1.32):
            item = _follow(field, c, M * k)
            if item:
                found.append(item)
    best = None
    for outside in found:
        c, M, outer, _ = outside
        r, _R = _radii(M)
        outline = c + _DIR @ M.T
        if any(
            cv.pointPolygonTest(poly, tuple(pt), True) < -0.19 * r
            for pt in outline[::8]
        ):
            continue
        if (outline.min(axis=0) < 2).any() or (
            outline.max(axis=0) >= np.array(gray.shape[::-1]) - 2
        ).any():
            continue
        for inside in found:
            d, N, inner, _ = inside
            if np.linalg.norm(d - c) > 0.09 * r:
                continue
            rel = np.linalg.norm((d - c + _DIR @ N.T) @ np.linalg.inv(M).T, axis=1)
            if (
                min(rel) < 0.52
                or max(rel) > 0.96
                or np.ptp(rel) > 0.18
                or np.mean(rel) > 0.92
                or (1 - max(rel)) * r < 2.5
            ):
                continue
            score = outer + inner - 0.65 * np.mean(rel) - np.std(rel)
            if best is None or score > best[0]:
                best = (score, outside, inside)
    return best


def _report(sample, pair, offset, cal):
    rows = []
    for name, (c, M, coverage, points) in zip(("outer", "inner"), pair):
        c = c + offset
        if cal:
            hull = np.asarray(cal["hull_px"], "f")
            if (
                hull.ndim != 2
                or hull.shape[1] != 2
                or len(hull) < 3
                or not np.isfinite(hull).all()
                or any(
                    cv.pointPolygonTest(hull, tuple(p), False) < 0
                    for p in c + _DIR @ M.T
                )
            ):
                raise ValueError("Rim outside control hull")
            c, M = _ellipse(image_to_plane(cal, points + offset))
            if not np.isfinite(M).all() or min(_radii(M)) <= 0:
                raise ValueError("Degenerate ellipse")
        rim = c + _DIR[::2] @ M.T
        if cal:
            rim = plane_to_image(cal, rim)
            if any(cv.pointPolygonTest(hull, tuple(p), False) < 0 for p in rim):
                raise ValueError("Projected rim outside control hull")
        for axis, v in zip(("major", "minor"), M.T[::-1]):
            ends = np.stack([c - v, c + v])
            if cal:
                ends = plane_to_image(cal, ends)
            rows.append(
                {
                    "frame": int(sample["frame"]),
                    "time_s": sample.get("time_s"),
                    "feature": f"ring_{name}_{axis}",
                    "endpoints": ends.tolist(),
                    "value": float(2 * np.linalg.norm(v)),
                    "unit": "mm" if cal else "px",
                    "scope": "board_projection" if cal else "image_contour",
                    "conditional": False,
                    "source": cal.get("source") if cal else "edges",
                    "holdout_mm": cal.get("holdout_mm") if cal else None,
                    "holdout_px": cal.get("holdout_px") if cal else None,
                    "pixel_check": bool(cal.get("valid")) if cal else None,
                    "coverage": round(coverage, 4),
                }
            )
            if axis == "major":
                rows[-1]["ellipse_px"] = rim.tolist()
    return rows


def rings(sample):
    """Return axes of the best supported pair in one product's native image region."""
    image = sample["image"]
    x, y, w, h = map(int, sample["bbox"])
    if min(w, h) < 24:
        return []
    pad = round(0.08 * max(w, h))
    left, top = max(0, x - pad), max(0, y - pad)
    offset = np.array([left, top])
    crop = image[top : y + h + pad, left : x + w + pad]
    if min(crop.shape[:2]) < 24:
        return []
    poly = sample.get("polygon")
    if poly is None or len(poly) < 3:
        poly = [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]
    outline = (np.asarray(poly) - offset).astype("f")
    result = _find(cv.cvtColor(crop, cv.COLOR_BGR2GRAY), outline)
    if result is None:
        return []
    cal = sample.get("calibration")
    if (
        cal
        and (cal.get("valid") or cal.get("nominal"))
        and cal.get("hull_px") is not None
        and cal.get("H") is not None
        and cal.get("source") != "optical_flow"
    ):
        try:
            return _report(sample, result[1:], offset, cal)
        except (ValueError, np.linalg.LinAlgError):
            pass
    return _report(sample, result[1:], offset, None)
