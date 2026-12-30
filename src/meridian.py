"""Agent-guided subpixel profile measurements on upright solids of revolution."""

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.optimize import least_squares

from axis_measure import measure
from eyes10 import read


def peak(line):
    j = int(np.argmax(line))
    if j == 0 or j == len(line) - 1:
        return float(j), 0.0
    a, b, c = line[j - 1 : j + 2]
    return j + 0.5 * (a - c) / min(a + c - 2 * b, -1e-9), float(b)


def observe(im, v, sigma):
    # Agent supplies envelope at tip and at a straight part of the body.
    top, body = np.array([v["tip"], v["body"]], float)
    x, y, r = top
    X, Y, R = body
    s = float(v["transition_y"])
    h, w = im.shape[:2]
    if not (
        3 * sigma < r < R
        and y + 2 * r < s < Y
        and s - 0.48 * R > 0
        and s + 0.52 * R + 4 < h
        and R >= 16
        and r >= 5
        and 0 < y - r
        and Y + 0.5 * R < h
        and min(x - 2 * r, X - 1.25 * R) > 0
        and max(x + 2 * r, X + 1.25 * R) < w
    ):
        raise ValueError("Check envelope, margins and vertical orientation")

    def edge(a, b, center, window, vertical=False):
        start, end = round(center - window), round(center + window)
        if not (0 <= a < b <= (w if vertical else h)) or not (
            0 <= start < end <= (h if vertical else w)
        ):
            raise ValueError("Edge band outside image")
        m = im[start:end, a:b] if vertical else im[a:b, start:end].transpose(1, 0, 2)
        g = np.linalg.norm(
            gaussian_filter1d(m.astype(float), sigma, order=1, axis=0), axis=2
        )
        i, strength = peak(np.median(g, axis=1))
        return start + i, strength

    sections = []
    for cy, cx, rad, spread in [(y + 0.65 * r, x, r, 0.25 * r), (Y, X, R, 0.44 * R)]:
        samples = []
        for j in np.linspace(cy - spread, cy + spread, 15):
            z = round(j)
            bounds = [edge(z - 2, z + 3, cx + k * rad, 0.22 * rad) for k in [-1, 1]]
            if min(b[1] for b in bounds) > 0:
                samples.append([b[0] for b in bounds])
        if len(samples) < 6:
            raise ValueError("Insufficient edge samples")
        a, b = np.median(samples, axis=0)
        sections.append(
            {
                "center": [(a + b) / 2, cy],
                "radius": (b - a) / 2,
                "edge_mad": np.median(abs(np.array(samples) - [a, b]), axis=0).tolist(),
                "count": len(samples),
            }
        )
    (tx, ty), (bx, by) = [q["center"] for q in sections]
    slope = (bx - tx) / (by - ty)

    def axis(z):
        return tx + slope * (z - ty)

    # A local quadratic gives the cap crown and apparent curvature.
    def scan(cx, rad, cy, window, stations):
        result = []
        for u in stations:
            i = round(cx + rad * u)
            pos, strength = edge(i - 2, i + 3, cy, window, True)
            if strength > 0:
                result.append([u, pos, strength])
        return np.array(result)

    crown = scan(tx, r, y, 0.48 * r, np.linspace(-0.7, 0.7, 25))
    if len(crown) < 10:
        raise ValueError("Crown not visible")
    u, t, _ = crown.T
    fit = least_squares(
        lambda p: p[0] + p[1] * u + p[2] * u * u - t, [y, 0, 0], loss="soft_l1"
    )
    radius = sections[1]["radius"]
    sides = scan(
        axis(s),
        radius,
        s,
        0.48 * R,
        np.r_[-np.arange(0.74, 0.99, 0.01), np.arange(0.74, 0.99, 0.01)],
    )
    bands = []
    for lo, hi in [(0.74, 0.82), (0.82, 0.90), (0.90, 0.96), (0.96, 1)]:
        z = []
        for sign in [-1, 1]:
            a = [p for u, p, g in sides if lo <= sign * u < hi]
            if len(a) < 2:
                raise ValueError("Transition obscured")
            z.append(float(np.median(a)))
        bands.append(
            {"range_r": [lo, hi], "left_right_y": z, "mean_y": float(np.mean(z))}
        )
    # Fit a tangent wall with a quadratic shoulder on each side.
    joints = []
    for sign in [-1, 1]:
        samples = []
        for row in np.linspace(s - 0.20 * R, s + 0.52 * R, 81):
            j = round(row)
            expected = X + (row - Y) * (X - x) / (Y - y) + sign * R
            pos, strength = edge(j - 2, j + 3, expected, 0.16 * R)
            if strength > 0:
                samples.append([(row - s) / R, sign * (pos - expected) / R])
        if len(samples) < 10:
            raise ValueError("Missing side wall")
        z, dr = np.array(samples).T

        def residual(p, z=z, dr=dr):
            offset, lean, joint, curve = p
            return offset + lean * z - curve * np.maximum(joint - z, 0) ** 2 - dr

        f = least_squares(
            residual,
            [0, 0, 0.18, 2],
            bounds=([-0.1, -0.15, -0.08, 0.4], [0.1, 0.15, 0.4, 6]),
            loss="cauchy",
            f_scale=0.013,
        )
        mask = abs(f.fun) < 0.02
        joints.append(
            {
                "y": s + R * f.x[2],
                "fit": f.x.tolist(),
                "mad_px": R * np.median(abs(f.fun)),
                "shoulder_inliers": int(sum(mask & (z < f.x[2] - 0.06))),
                "wall_inliers": int(sum(mask & (z > f.x[2]))),
                "samples": samples,
            }
        )
    # Both sides share one transition station and curvature. Allow separate
    # offsets and small wall inclinations to accommodate perspective.
    pairs = [np.array(j["samples"]).T for j in joints]

    def coupled(p):
        return np.r_[
            np.concatenate(
                [
                    p[i] + p[i + 2] * t - p[5] * np.maximum(p[4] - t, 0) ** 2 - d
                    for i, (t, d) in enumerate(pairs)
                ]
            ),
            p[2:4] * 0.6,
        ]

    common = least_squares(
        coupled,
        [0, 0, 0, 0, 0.18, 2],
        bounds=([-0.1, -0.1, -0.15, -0.15, -0.08, 0.4], [0.1, 0.1, 0.15, 0.15, 0.4, 6]),
        loss="soft_l1",
        f_scale=0.01,
    )
    shared_y = s + R * (common.x[4] - np.sqrt(0.05 / common.x[5]))
    inset_y = [
        np.mean([j["y"] - R * np.sqrt(inset / j["fit"][3]) for j in joints])
        for inset in (0.1, 0.05, 0.02)
    ]
    flags = []
    if any(
        j["shoulder_inliers"] < 6
        or j["wall_inliers"] < 10
        or j["mad_px"] > 0.02 * R
        or max(abs(j["fit"][2] - 0.16) / 0.24, abs(j["fit"][3] - 3.2) / 2.8) > 0.995
        for j in joints
    ):
        flags.append("Weak or boundary-limited shoulder fit")
    if any(abs(b["left_right_y"][0] - b["left_right_y"][1]) > 0.08 * R for b in bands):
        flags.append("Asymmetric transition, inspect occlusions")
    if max(sections[1]["edge_mad"]) > 0.04 * R or abs(radius / R - 1) > 0.07:
        flags.append("Check body silhouette against agent envelope")
    result = {
        "inset_y": inset_y,
        "shared_fit": common.x.tolist(),
        "shared95_y": shared_y,
        "flags": flags,
        "joints": joints,
        "id": v["id"],
        "sections": sections,
        "axis_dx_dy": slope,
        "crown_poly": fit.x.tolist(),
        "crown_mad": float(np.median(abs(fit.fun))),
        "bands": bands,
        "edge_samples": sides.tolist(),
    }
    if "ticks_xy" in v:
        ticks = np.asarray(v["ticks_xy"], float)
        if (
            ticks.ndim != 2
            or ticks.shape[1] != 2
            or len(ticks) < 3
            or not np.isfinite(ticks).all()
            or np.ptp(ticks[:, 1]) == 0
        ):
            raise ValueError("Need vertical ruler")
        m, b = np.polyfit(ticks[:, 1], ticks[:, 0], 1)
        result["ruler_dx_dy"] = m
        result["models"] = {}
        for name, k in [
            ("level", 0.0),
            ("local", slope),
            ("bisector", (slope + m) / 2),
            ("ruler", m),
        ]:

            def height(z, k=k):
                # Intersect a proposed equal-height line with the ruler.
                p = (z + k * (axis(z) - b)) / (1 + k * m)
                return measure(
                    {
                        "id": v["id"],
                        "ticks": ticks[:, 1],
                        "step_mm": v["step_mm"],
                        "ends": [p, ticks[-1, 1]],
                        "support_mm_from_first_tick": v["support_mm_from_first_tick"],
                    }
                )["estimate_mm"]

            result["models"][name] = [
                height(point)
                for point in [fit.x[0]]
                + [a["mean_y"] for a in bands]
                + [np.mean([j["y"] for j in joints])]
                + inset_y
                + [shared_y]
            ]
    return result


def meridian(options, out=None):
    sigma = float(options.get("sigma", 2))
    if not 0.5 <= sigma <= 10 or not 1 <= len(options["views"]) <= 40:
        raise ValueError("Check sigma and views")
    import hashlib

    seen = set()
    rows = []
    groups = {}
    for v in options["views"]:
        im = read(v["path"])
        key = (v.get("group", v["id"]), hashlib.sha256(im).hexdigest())
        if key in seen or any(q["id"] == v["id"] for q in rows):
            raise ValueError("Duplicate view in group or repeated ID")
        seen.add(key)
        row = observe(im, v, sigma)
        rows.append(row)
        if "group" in v and "models" in row:
            groups.setdefault(v["group"], []).append(row)
    summary = {}
    for group, items in groups.items():
        if len(items) < 2:
            continue
        stats = {}
        for model in items[0]["models"]:
            a = np.array([q["models"][model] for q in items])
            stats[model] = {
                "median_mm": np.median(a, axis=0).tolist(),
                "range_mm": np.ptp(a, axis=0).tolist(),
                "omit_one_mm": [
                    np.median(np.delete(a, i, axis=0), axis=0).tolist()
                    for i in range(len(a))
                ],
            }
        summary[group] = {
            "ids": [q["id"] for q in items],
            "models": stats,
            "flagged": [q["id"] for q in items if q["flags"]],
        }
    return {
        "groups": summary,
        "columns": [
            "crown",
            "band74_82",
            "band82_90",
            "band90_96",
            "band96_100",
            "tangent",
            "wall90",
            "wall95",
            "wall98",
            "shared95",
        ],
        "status": "review",
        "observations": rows,
        "issues": [
            "Check edge samples and occlusions. Transition bands are distinct landmarks. Equal-height models assume a common support and approximate depth."
        ],
    }
