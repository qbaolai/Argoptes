"""Automatic graduation tracks with reserved tick validation."""

import cv2 as cv
import numpy as np
from scipy.optimize import least_squares

from eyes10 import check, inside, points, read, save
from rangefit import hashes, label


def candidates(gray, threshold):
    contours = cv.findContours(
        cv.threshold(gray, threshold, 255, cv.THRESH_BINARY)[1],
        cv.RETR_LIST,
        cv.CHAIN_APPROX_SIMPLE,
    )[0]
    ends = []
    for contour in contours:
        _x, _y, w, h = cv.boundingRect(contour)
        if max(w, h) < 7 or max(w, h) > max(gray.shape) * 0.14 or min(w, h) < 3:
            continue
        center, (a, b), angle = cv.minAreaRect(contour)
        if (
            min(a, b) > max(gray.shape) * 0.012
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


def detect(im, pitch):
    check(0 < pitch < 100, "Specify the smallest tick spacing in mm")
    gray = cv.GaussianBlur(cv.cvtColor(im, cv.COLOR_BGR2GRAY), (5, 5), 1)
    rows = []
    for th in [110, 155, 75, 200]:
        for p, n in candidates(gray, th):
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
    from scipy.signal import find_peaks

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
    pitch = float(v["tick_mm"])
    cal = detect(im, pitch)
    cal["rings"] = holes(im, cal) if v.get("circular_holes") is True else []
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
    cal["segments"] = []
    for segment in v.get("segments", []):
        pair = points([segment["a"], segment["b"]], 2, 2)
        inside(pair, im.shape[1], im.shape[0])
        uv = pair - cal["origin"]
        along = uv @ cal["direction"]
        table = cal["calibrated_axis_px"]
        check(
            np.max(abs(uv @ cal["normal"])) < 3 * cal["scale_px_per_mm"],
            "Measure on the graduated edge only",
        )
        check(
            along.min() >= table[0] and along.max() <= table[-1],
            "No extrapolation past ticks",
        )
        dist = float(abs(np.diff(np.interp(along, table, data[:, 2]))[0]))
        uncertainty = np.hypot(np.sqrt(2) * cal["check_rms_mm"], dist * cal["spread"])
        cal["segments"].append({"mm": dist, "sensitivity_mm": float(uncertainty)})
        a, b = np.rint(pair).astype(int)
        cv.line(im, a, b, (255, 255, 0), 3, cv.LINE_AA)
        pos = np.clip(
            (a + b) // 2, [0, 30], [max(0, im.shape[1] - 240), im.shape[0] - 5]
        )
        cv.putText(im, f"{dist:.3f} mm", tuple(pos), 0, 1, (0, 0, 0), 5, cv.LINE_AA)
        cv.putText(im, f"{dist:.3f} mm", tuple(pos), 0, 1, (255, 255, 0), 2, cv.LINE_AA)
    return cal


def ruler(o, out):
    check(len(o["views"]) == 1, "One ruler view required")
    v = o["views"][0]
    im = read(v["path"])
    cal = auto(im, v, out, 1)
    label(
        im,
        f"{cal['count']} ticks | {cal['scale_px_per_mm']:.2f} px/mm | check RMS {cal['corrected_rms_px']:.2f} px",
    )
    pic = save(out, "map1.png", im)
    return {
        "status": "review",
        "issues": [
            "Confirm smallest tick pitch. Only distances along ruler are calibrated."
        ],
        "scale": cal,
        "map": pic,
        "output_sha256": hashes(out),
    }
