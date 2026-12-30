import numpy as np
import cv2, math


def detect(im, a, b):
    pitch = 0
    x, X = sorted([round(a[0]), round(b[0])])
    y, Y = sorted([round(a[1]), round(b[1])])
    g = im[y:Y, x:X]
    vertical = Y - y > X - x
    if vertical:
        g = g.transpose(1, 0, 2)
    h, w = g.shape[:2]
    if h < 5 or w < 44:
        raise ValueError("Select a longer region.")
    g0 = g
    g = cv2.cvtColor(g, cv2.COLOR_BGR2GRAY).astype(float)
    z = g - np.median(g, axis=1, keepdims=True)
    best = None
    yellow = g0[:, :, 1].astype(float) - g0[:, :, 0]
    for kind, z0 in [("gold", yellow), ("light", z), ("dark", -z)]:
        if kind == "gold" and np.percentile(yellow, 95) < 26:
            continue
        profile = np.maximum(z0 - 18, 0).sum(0)
        if profile.max() < 40:
            continue

        def sample(x):
            return np.interp(x, np.arange(w), profile)

        for frac in np.arange(0.25, 0.96, 0.04):
            edges = np.diff(np.r_[0, (profile > profile.max() * frac).astype(int), 0])
            p = [
                (i + j - 1) / 2
                for i, j in zip(np.where(edges == 1)[0], np.where(edges == -1)[0])
                if j - i >= 2
            ]
            if len(p) > 100:
                continue
            for i, left in enumerate(p):
                for right in p[i + 1 :]:
                    span = right - left
                    if span < w * 0.06 or span < 40:
                        continue
                    for count in (20, 10):
                        if pitch and count * pitch != 10:
                            continue
                        step = span / count
                        if step < 3:
                            continue
                        # Reject aliases that skip two or more strong ticks in each interval.
                        mid = left + step * np.arange(count)
                        if (
                            min(
                                np.median(sample(mid + step * r))
                                for r in (1 / 3, 2 / 3)
                            )
                            > 0.36 * profile.max()
                        ):
                            continue
                        if np.median(sample(mid + step / 4)) > 0.42 * profile.max():
                            continue
                        anchors = np.linspace(left, right, count + 1)
                        peak = sample(anchors)
                        valleys = sample(anchors[:-1] + step / 2)
                        delta = peak[1:-1] - (valleys[1:] + valleys[:-1]) / 2
                        if np.mean(delta > profile.max() * 0.035) < 0.8:
                            continue
                        major = min(peak[0], peak[-1])
                        if not pitch and (
                            major < 0.42 * profile.max()
                            or major < 1.06 * np.percentile(peak[1:-1], 90)
                        ):
                            continue
                        if (
                            not pitch
                            and count == 10
                            and np.median(valleys) > 0.28 * np.median(peak)
                        ):
                            continue
                        if count == 20 and np.median(peak[1::2]) < 0.22 * np.median(
                            peak[::2]
                        ):
                            continue
                        score = (
                            (major + np.mean(peak) - np.mean(valleys)) / profile.max()
                            + 0.3 * (kind == "gold")
                            - 0.02 * span / w
                        )
                        if best is not None and score <= best[0]:
                            continue
                        centers = []
                        for t in anchors:
                            xx = np.arange(
                                max(0, round(t - 0.34 * step)),
                                min(w, round(t + 0.34 * step) + 1),
                            )
                            weights = profile[xx] - profile[xx].min()
                            centers.append(
                                np.average(xx, weights=weights) if weights.sum() else t
                            )
                        fit = np.polyfit(np.arange(count + 1), centers, 1)
                        ends = np.polyval(fit, [0, count])
                        err = float(np.std(np.diff(centers) / step))
                        if err > 0.15:
                            continue
                        points = [
                            [x + h / 2, y + t] if vertical else [x + t, y + h / 2]
                            for t in ends.tolist()
                        ]
                        sub = sample(anchors[:-1] + step * 0.25)
                        other = sample(anchors[:-1] + step * 0.75)
                        fine = (
                            count == 10
                            and np.mean(
                                valleys - (sub + other) * 0.5 > profile.max() * 0.025
                            )
                            >= 0.5
                        )
                        intervals = 20 if fine else count
                        best = (
                            score,
                            points,
                            dict(
                                fit_intervals=count,
                                possible_half_mm=bool(intervals == 20),
                                polarity=kind,
                                spacing_cv=round(err, 4),
                                estimated_px_mm=float(fit[0] * count / 10),
                            ),
                        )
    if best is None:
        raise ValueError(
            "Unclear spacing. Include three cm marks or manually pick two ticks."
        )
    return best[1:]


def projected(points, ref):
    a, b = np.array(ref["points"])
    v = b - a
    return abs(float(np.diff(points, axis=0)[0] @ v)) * ref["mm"] / float(v @ v)


def reference(points, mm):
    p = np.asarray(points, float)
    if len(p) < 3 or not np.isfinite(p).all() or not np.isfinite(mm) or mm <= 0:
        raise ValueError("Select at least three equally spaced marks.")
    v = p[-1] - p[0]
    length = np.linalg.norm(v)
    if length < 10:
        raise ValueError("Anchors too close.")
    u = v / length
    loc = (p - p[0]) @ u
    steps = np.diff(loc)
    if min(steps) < 0.7 * max(steps) or max(
        abs((p - p[0]) @ np.array([-u[1], u[0]]))
    ) > 0.1 * min(steps):
        raise ValueError("Check anchor order and spacing.")
    return dict(
        points=[points[0], points[-1]],
        mm=mm * (len(p) - 1),
        px_mm=float(length / mm / (len(p) - 1)),
        method="multi",
        marks=points,
        interval_mm=mm,
        local_px_mm=(steps / mm).tolist(),
        variation_pct=float(100 * (max(steps) / min(steps) - 1)),
    )


def compute(points, ref):
    if "marks" not in ref:
        return dict(mm=math.dist(*points) / ref["px_mm"])
    p = np.array(ref["marks"])
    u = p[-1] - p[0]
    u = u / np.linalg.norm(u)
    loc = (p - p[0]) @ u
    q = np.array(points) - p[0]
    xs = q @ u
    i = np.clip(np.searchsorted(loc, xs) - 1, 0, len(loc) - 2)
    along = (i + (xs - loc[i]) / (loc[i + 1] - loc[i])) * ref["interval_mm"]
    cross = abs(float((q[1] - q[0]) @ np.array([-u[1], u[0]])))
    warnings = []
    if min(xs) < 0 or max(xs) > loc[-1]:
        warnings.append("outside_marks")
    if cross > 0.1 * math.dist(*points):
        warnings.append("off_axis")
    if ref["variation_pct"] > 3:
        warnings.append("scale_drift")
    return dict(mm=float(abs(along[1] - along[0])), warnings=warnings)
