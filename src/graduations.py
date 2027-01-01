"""Automatic graduation tracks with reserved tick validation."""

import cv2 as cv
import numpy as np
from scipy.optimize import least_squares

# Import native signal dependencies before FastMCP starts reading stdin.
# A first import from a Windows tool call can block while loading ODEPACK.
from scipy.signal import find_peaks

from eyes10 import check, read, save
from rangefit import hashes
from scale_check import assess, check_query, midphase, millimetres, row_hypotheses, span


def candidates(gray, threshold, full_size=None):
    size = max(gray.shape) if full_size is None else full_size
    contours = cv.findContours(
        cv.threshold(gray, threshold, 255, cv.THRESH_BINARY)[1],
        cv.RETR_LIST,
        cv.CHAIN_APPROX_SIMPLE,
    )[0]
    ends = []
    for contour in contours:
        _x, _y, w, h = cv.boundingRect(contour)
        if max(w, h) < 7 or max(w, h) > size * 0.14 or min(w, h) < 3:
            continue
        center, (a, b), angle = cv.minAreaRect(contour)
        if (
            min(a, b) > size * 0.012
            or min(a, b) < 2
            or max(a, b) < 1.18 * min(a, b)
            or cv.contourArea(contour) < 0.5 * a * b
        ):
            continue
        theta = np.deg2rad(angle + (90 if b > a else 0))
        vec = np.array([np.cos(theta), np.sin(theta)]) * max(a, b)
        for side in (-1, 1):
            ends.append([*(center + side * vec / 2), *(-side * vec), min(a, b)])
    if len(ends) < 24:
        return
    p = np.array(ends)
    stride = max(1, max(gray.shape) / 1300)
    canvas = np.zeros(np.ceil(np.array(gray.shape) / stride).astype(int) + 2, "uint8")
    u = np.rint(p[:, :2] / stride).astype(int)
    u = np.clip(u, 0, canvas.shape[::-1] - np.ones(2, int))
    canvas[u[:, 1], u[:, 0]] = 255
    lines = cv.HoughLines(canvas, 1, np.pi / 720, 10)
    if lines is None:
        return
    for rho, theta in lines[:25, 0]:
        normal = np.array([np.cos(theta), np.sin(theta)])
        for sign in (1, -1):
            length = np.linalg.norm(p[:, 2:4], axis=1)
            mask = (abs(p[:, :2] @ normal - rho * stride) < 2.2 * stride) & (
                p[:, 2:4] @ normal * sign > 0.88 * length
            )
            if mask.sum() >= 15:
                yield p[mask], normal * sign


def track(p, n):
    axis = np.array([n[1], -n[0]])
    p = p[(p[:, :2] @ axis).argsort()]
    t = p[:, :2] @ axis
    gaps = np.diff(t)
    step = np.median(gaps)
    if step < 5 or not 1.25 < step / np.median(p[:, 4]) < 14:
        return
    # Infer missing graduations from a local pitch, then fit a fractional linear map.
    local = np.array([np.median(gaps[max(0, i - 6) : i + 7]) for i in range(len(gaps))])
    if local.min() < 0.5 * step or local.max() > 1.65 * step:
        return
    jumps = np.rint(gaps / local)
    if jumps.max() > 10 or np.mean(jumps == 1) < 0.62:
        return
    idx = np.r_[0, jumps.cumsum()]
    idx -= np.median(idx)
    test = np.arange(len(t)) % 5 == 2

    def solve(m):
        z = idx[m]
        k = np.linalg.lstsq(
            np.column_stack((np.ones(len(z)), z, -z * t[m])), t[m], rcond=None
        )[0]
        return (k[0] + k[1] * idx) / (1 + k[2] * idx)

    pred = solve(~test)
    good = abs(pred - t) < 0.21 * step
    if good.sum() < 0.85 * len(p):
        return
    keep = good & ~test
    if np.ptp(idx[keep]) < 15:
        return
    pred = solve(keep)
    error = abs(pred - t)
    score = good.sum() - np.median(error) / step * 100
    return score, p, idx, test, axis, n, step


def detect(im, pitch, roi=None):
    if roi is not None:
        check(
            isinstance(roi, list)
            and len(roi) == 4
            and all(type(v) is int for v in roi),
            "ruler_roi must be integer [x,y,width,height]",
        )
        a, b, w, h = roi
        check(
            0 <= a
            and 0 <= b
            and min(w, h) >= 12
            and a + w <= im.shape[1]
            and b + h <= im.shape[0],
            "Invalid ruler_roi bounds",
        )
        crop = im[b : b + h, a : a + w]
    else:
        a, b = 0, 0
        crop = im
    cal = _detect(crop, pitch, max(im.shape[:2]))
    if roi is not None:
        cal["ruler_roi"] = roi
        cal["origin"] = (np.asarray(cal["origin"]) + [a, b]).tolist()
        for row in cal["row_hypotheses"]:
            for k in ("a", "b"):
                row[k] = (np.asarray(row[k]) + [a, b]).tolist()
        for tick in cal["ticks"]:
            tick[0] += a
            tick[1] += b
    return cal


def _detect(im, pitch, size):
    check(0 < pitch < 100, "Specify the smallest tick spacing in mm")
    gray = cv.GaussianBlur(cv.cvtColor(im, cv.COLOR_BGR2GRAY), (5, 5), 1)
    rows = []
    for th in [110, 155, 75, 200]:
        for p, n in candidates(gray, th, size):
            result = track(p, n)
            if result is not None:
                rows.append(result)
    check(rows, "No reliable tick sequence")
    _, p, idx, test, axis, n, step = max(rows, key=lambda r: r[0])
    x = idx * pitch
    fit = ~test
    origin = p[:, :2].mean(0)

    def model(k):
        return k[:2] + x[:, None] * k[2:4] / (1 + k[4] * x[:, None])

    def fun(k):
        return (model(k)[fit] - p[fit, :2]).ravel()

    res = least_squares(fun, np.r_[origin, axis * step / pitch, 0.0], loss="soft_l1")
    k = res.x
    check(res.success and np.max(abs(k[4] * x)) < 0.5, "Unstable perspective")

    scale = float(np.linalg.norm(k[2:4]))
    # Probe across the entire frame at two depths inside the tick strip.
    direction = k[2:4] / scale
    extent = int(np.hypot(*gray.shape))
    u = np.arange(-extent, extent, dtype=float)
    base = k[:2] + u[:, None] * direction
    samples = base[None] + np.linspace(0.23, 0.62, 8)[:, None, None] * step * n
    signal = cv.remap(
        gray, samples.astype("f"), None, cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE
    ).mean(0)

    def at(xy):
        return cv.remap(
            gray, xy.astype("f").reshape(-1, 1, 2), None, cv.INTER_LINEAR
        ).astype(float)

    middle = p[:, :2] + p[:, 2:4] * 0.4
    polarity = np.sign(
        np.median(
            at(middle)
            - 0.5
            * (
                at(middle + step * direction * 0.50)
                + at(middle - step * direction * 0.50)
            )
        )
    )
    sign = polarity
    peaks, _ = find_peaks(sign * signal, prominence=25, distance=0.6 * step)
    loc = u[peaks]
    with np.errstate(divide="ignore", invalid="ignore"):
        phase = loc / (scale - loc * k[4]) / pitch
    mask = (abs(loc) < extent - step) & np.isfinite(phase) & (abs(phase) < 1e5)
    check(mask.sum() >= 16, "No contrast at tick line")
    phase = phase[mask]
    ticks = np.r_[0, np.cumsum(np.rint(np.diff(phase)))]
    ticks += np.rint(np.median(phase - ticks))
    chunks = np.split(np.arange(len(ticks)), np.flatnonzero(np.diff(ticks) > 4) + 1)
    chunk = max(chunks, key=len)
    peaks, ticks = peaks[mask][chunk], ticks[chunk]
    check(
        len(peaks) >= 16 and np.mean(np.diff(ticks) == 1) > 0.65,
        "Sparse or aliased ruler",
    )
    refined = []
    radius = max(2, int(step * 0.43))
    for peak in peaks:
        span = np.arange(peak - radius, peak + radius + 1)
        val = sign * signal[span]
        refined.append(np.average(u[span], weights=val - val.min() + 1e-8))
    x = ticks * pitch
    loc = np.array(refined)
    test = np.arange(len(x)) % 5 == 2
    fit = ~test

    def proj(q):
        return q[0] + q[1] * x / (1 + q[2] * x)

    q = least_squares(
        lambda q: (proj(q) - loc)[fit], [0, scale, k[4]], loss="soft_l1"
    ).x
    pred = proj(q)
    err = pred - loc

    linear = np.polyval(np.polyfit(x[fit], loc[fit], 1), x)
    check(
        np.min(1 + q[2] * x) > 0.5 and q[1] > 0 and rms(err[test]) < step * 0.23,
        "Inconsistent check ticks",
    )
    # Check a smooth local scale correction on a second split within training.
    tune = fit & (np.arange(len(x)) % 4 == 1)
    train = fit & ~tune

    def curve(mask):
        return np.polyval(np.polyfit(x[mask], loc[mask], 3), x)

    alt = curve(train)
    plain = least_squares(lambda b: (proj(b) - loc)[train], q, loss="soft_l1").x
    use_curve = len(x) >= 40 and rms((alt - loc)[tune]) < 0.85 * rms(
        (proj(plain) - loc)[tune]
    )
    corrected = curve(fit) if use_curve else pred
    check(rms((corrected - loc)[test]) < step * 0.23, "Local correction failed")
    check(np.all(np.diff(corrected) > 0), "Nonmonotonic projection")
    dots = k[:2] + loc[:, None] * direction
    # Leave contiguous regions out to expose systematic scale drift.
    scales = []
    for block in np.array_split(np.where(fit)[0], 5):
        m = fit.copy()
        m[block] = False
        scales.append(
            least_squares(lambda b, m=m: (proj(b) - loc)[m], q, loss="soft_l1").x[1]
        )
    spread = max(float(np.std(scales) / q[1]), rms(err[test]) / np.ptp(loc))
    stats = {
        "calibrated_axis_px": (corrected - q[0]).tolist(),
        "tick_mm": pitch,
        "check_rms_mm": rms((corrected - loc)[test]) / float(q[1]),
        "count": len(x),
        "check_count": int(test.sum()),
        "scale_px_per_mm": float(q[1]),
        "linear_scale_px_per_mm": float(np.polyfit(x[fit], loc[fit], 1)[0]),
        "spread": float(spread),
        "shortest_px": float(np.ptp(loc)),
        "linear_rms_px": rms((linear - loc)[test]),
        "projective_rms_px": rms(err[test]),
        "corrected_rms_px": rms((corrected - loc)[test]),
        "curve_used": bool(use_curve),
        "origin": (k[:2] + q[0] * direction).tolist(),
        "direction": direction.tolist(),
        "normal": n.tolist(),
        "gradient": float(q[2]),
        "ticks": np.column_stack(
            (dots, x, test, loc - linear, -err, loc - corrected)
        ).tolist(),
    }
    stats["row_hypotheses"] = row_hypotheses(rows)
    stats["midphase"] = midphase(im, stats)
    return stats


def rms(e):
    return float(np.sqrt(np.mean(e**2)))


def holes(im, cal):
    """Candidate circular apertures on the graduated side. No known diameter."""
    s = cal["scale_px_per_mm"]
    o = np.array(cal["origin"])
    n = np.array(cal["normal"])
    gray = cv.cvtColor(im, cv.COLOR_BGR2GRAY)
    gray = cv.GaussianBlur(gray, (0, 0), max(1, s * 0.12))
    rings = []
    for value in (50, 80, 130, 190):
        contours = cv.findContours(
            cv.threshold(gray, value, 255, cv.THRESH_BINARY)[1],
            cv.RETR_LIST,
            cv.CHAIN_APPROX_SIMPLE,
        )[0]
        for c in contours:
            if len(c) < 24 or cv.contourArea(c) < s * s * 9:
                continue
            center, (a, b), angle = cv.fitEllipse(c)
            if not (
                3 * s < a <= b < 23 * s
                and a > 0.7 * b
                and 4 * s < (center - o) @ n < 30 * s
            ):
                continue
            if abs(cv.contourArea(c) / (np.pi * a * b * 0.25) - 1) > 0.055:
                continue
            if any(np.linalg.norm(np.subtract(center, r[0])) < 0.55 * b for r in rings):
                continue
            rings.append((center, (a, b), angle))
    return rings


def pose(cal, K, offset):
    # The directional derivative and homogeneous denominator recover the
    # camera-space ruler axis for each hypothetical focal length.
    inv = np.linalg.inv(K)
    ray = inv @ np.r_[cal["origin"], 1.0]
    d = inv @ np.r_[np.array(cal["direction"]) * cal["scale_px_per_mm"], 0.0]
    u = d + cal["gradient"] * ray
    depth = 1 / np.linalg.norm(u)
    u *= depth
    v = np.cross([0, 0, 1], u)
    v /= np.linalg.norm(v)
    z = np.cross(u, v)
    # A circle's two orthogonal vanishing points are conjugate under its
    # image conic. Fit the one remaining rotation about u by consensus.
    tilts = []
    for center, (a, b), angle in cal.get("rings", []):
        c, s = np.cos(np.deg2rad(angle)), np.sin(np.deg2rad(angle))
        B = np.array([[c, s], [-s, c]]) / np.array([[a / 2], [b / 2]])
        M = B @ np.column_stack((np.eye(2), -np.array(center))) @ K
        polar = (M @ u) @ M - u[2] * np.array([0, 0, 1])
        if abs(polar @ z) > 1e-8:
            tilts.append(float(-(polar @ v) / (polar @ z)))
    if len(tilts) >= 3 and np.std(tilts) < 0.06 and abs(np.median(tilts)) < 0.5:
        v = v + np.median(tilts) * z
        v /= np.linalg.norm(v)
        z = np.cross(u, v)
        mode = "circle consensus"
    else:
        mode = "minimum transverse tilt"
    R = np.column_stack((u, v, z))
    C = -R.T @ ray * depth
    C[2] -= offset
    check(C[2] < 0, "Camera below support")
    return R, C, mode


def auto(im, v, out, i):
    controls = v.get("numbered_spans", [])
    check(
        isinstance(controls, list) and len(controls) <= 32,
        "Supply at most 32 numbered controls",
    )
    inferred = "tick_mm" not in v
    check(
        not inferred or len(controls) >= 2,
        "Supply tick_mm or two disjoint numbered_spans",
    )
    pitch = 1.0 if inferred else millimetres(v["tick_mm"])
    cal = detect(im, pitch, v.get("ruler_roi"))
    cal["decision"] = assess(cal, controls, inferred, im.shape)
    pitch = cal["tick_mm"]
    cal["rings"] = holes(im, cal) if v.get("circular_holes") is True else []
    if "ruler_roi" in cal:
        x, y, w, h = cal["ruler_roi"]
        cv.rectangle(im, (x, y), (x + w - 1, y + h - 1), (130, 230, 190), 2)
    for row in cal["row_hypotheses"][1:]:
        a, b = np.rint([row["a"], row["b"]]).astype(int)
        cv.line(im, a, b, (60, 60, 245), 3, cv.LINE_AA)
    for ring in cal["rings"]:
        cv.ellipse(im, ring, (80, 210, 60), 3, cv.LINE_AA)
    data = np.array(cal["ticks"])
    np.savetxt(
        out / f"ticks{i}.csv",
        data,
        delimiter=",",
        header="x_px,y_px,station_mm,check,linear_error_px,projective_error_px,corrected_error_px",
        comments="",
    )
    for x, y, station, test, *_ in data:
        color = (255, 80, 200) if test else (0, 170, 255)
        pt = np.array([x, y])
        end = pt + np.array(cal["normal"]) * pitch * cal["scale_px_per_mm"] * 0.8
        cv.line(
            im,
            tuple(np.rint(pt).astype(int)),
            tuple(np.rint(end).astype(int)),
            color,
            2,
            cv.LINE_AA,
        )
    occupied = []
    for j, (control, item) in enumerate(zip(controls, cal["numbered_spans"]), 1):
        pair = [control["a"], control["b"]]
        color = (60, 60, 245) if abs(item["relative_error"]) > 0.02 else (100, 245, 105)
        _annotate(
            im,
            pair,
            f"{item['role'].upper()} {j} {item['observed_mm']:.2f}/{item['nominal_mm']:g} mm",
            color,
            cal,
            occupied,
        )
    cal["segments"] = []
    for j, segment in enumerate(v.get("segments", []), 1):
        pair, stations, dist = span(cal, segment, im.shape)
        uncertainty = np.hypot(np.sqrt(2) * cal["check_rms_mm"], dist * cal["spread"])
        reason = check_query(cal, stations)
        entry = {"mm": dist, "sensitivity_mm": float(uncertainty), "reason": reason}
        text = f"RAW {j} {dist:.3f} mm"
        if reason == "PITCH_PLAUSIBLE":
            entry["conditional_mm"] = dist
            text = f"AXIS {j} {dist:.3f} mm"
        cal["segments"].append(entry)
        _annotate(im, pair, text, (255, 255, 0), cal, occupied)
    dec = cal["decision"]
    _caption(
        im,
        dec["reason"],
        (8, im.shape[0] - 12),
        (100, 245, 105) if dec["state"] == "conditional" else (60, 120, 255),
    )
    return cal


def _style(im, text):
    size = max(0.42, min(1.25, im.shape[1] / 1900))
    thickness = max(1, round(size * 1.5))
    w = cv.getTextSize(text, 0, size, thickness)[0][0]
    size = min(size, size * max(10, im.shape[1] - 18) / max(1, w))
    return size, thickness


def _caption(im, text, pos, color):
    size, thickness = _style(im, text)
    w, h = cv.getTextSize(text, 0, size, thickness)[0]
    pos = np.clip(
        pos, [5, h + 6], [max(6, im.shape[1] - w - 6), im.shape[0] - 10]
    ).astype(int)
    cv.putText(im, text, pos, 0, size, (0, 0, 0), thickness + 3, cv.LINE_AA)
    cv.putText(im, text, pos, 0, size, color, thickness, cv.LINE_AA)


def _annotate(im, pair, text, color, cal, occupied):
    a, b = np.rint(pair).astype(int)
    cv.line(im, a, b, color, 3, cv.LINE_AA)
    for point in (a, b):
        cv.circle(im, point, 6, color, 2, cv.LINE_AA)
    # Place label boxes clear of the tick strip. Prefer the unprinted
    # side and stagger neighbouring labels if space permits.
    n = np.asarray(cal["normal"])
    mid = 0.5 * (a + b)
    anchor = mid - n * ((mid - cal["origin"]) @ n)
    size, thickness = _style(im, text)
    (w, h), baseline = cv.getTextSize(text, 0, size, thickness)
    half = np.array([w / 2 + 9, (h + baseline) / 2 + 6])
    step = cal["scale_px_per_mm"] * cal["tick_mm"]
    bounds = np.array(im.shape[1::-1])
    stride = 2 * min(half / np.maximum(abs(n), 1e-6))
    options = []
    for lane in range(8):
        for sign in (-1, 1):
            gap = (3 if sign < 0 else 9) * step + lane * stride
            target = anchor + sign * n * (gap + abs(n) @ half)
            box = np.clip(target, half, bounds - half)
            overlaps = sum(
                int((abs(box - other) < half + extent).all())
                for other, extent in occupied
            )
            clearance = (box - anchor) @ (sign * n) - abs(n) @ half
            score = (
                overlaps * 1e4
                + max(0, step - clearance) * 100
                + np.linalg.norm(box - mid)
            )
            options.append((score, box))
    _, box = min(options, key=lambda item: item[0])
    occupied.append((box, half))
    edge = np.clip(mid, box - half, box + half)
    cv.line(
        im,
        tuple(np.rint(mid).astype(int)),
        tuple(np.rint(edge).astype(int)),
        color,
        1,
        cv.LINE_AA,
    )
    _caption(im, text, box + [-w / 2, (h - baseline) / 2], color)


def ruler(o, out):
    check(len(o["views"]) == 1, "One ruler view required")
    v = o["views"][0]
    im = read(v["path"])
    cal = auto(im, v, out, 1)
    _caption(
        im,
        f"{cal['count']} ticks | {cal['scale_px_per_mm']:.2f} px/mm | check RMS {cal['corrected_rms_px']:.2f} px",
        (8, 10),
        (255, 255, 255),
    )
    pic = save(out, "map1.png", im)
    return {
        "status": "review",
        "issues": [
            cal["decision"]["next"],
            "Raw mm and sensitivity assume pitch. Only conditional_mm has passed a numbered check.",
        ],
        "scale": cal,
        "map": pic,
        "output_sha256": hashes(out),
    }
