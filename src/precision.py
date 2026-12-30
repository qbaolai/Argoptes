"""Metric mappings. Never infer metric depth from a single planar target."""

import numpy as np
import cv2, math
from ruler import reference as legacy_reference, compute as legacy_compute


def fit(x, y, projective):
    A = np.column_stack([x, np.ones_like(x), -x * y])
    if not projective:
        A[:, 2] = 0
    return np.linalg.lstsq(A, y, rcond=None)[0]


def evaluate(x, p):
    a, b, c = p
    den = 1 + c * x
    if np.min(den) < 0.3:
        raise ValueError("Anchors too oblique or outside calibration.")
    return (a * x + b) / den


def reference(points, mm):
    ref = legacy_reference(points, mm)
    p = np.asarray(points, float)
    v = p[-1] - p[0]
    x = (p - p[0]) @ v / (v @ v)
    y = np.arange(len(x)) * mm
    residual = {}
    for model in ("affine", "projective"):
        proj = model == "projective"
        if len(x) == 3 and proj:
            continue
        errors = []
        for i in range(len(x)):
            mask = np.arange(len(x)) != i
            coeff = fit(x[mask], y[mask], proj)
            errors.append(float(evaluate(x[i], coeff) - y[i]))
        residual[model] = float(np.sqrt(np.mean(np.square(errors))))
    model = "affine"
    if len(x) == 3:
        model = "projective" if ref["variation_pct"] > 2 else "affine"
    elif residual["projective"] < 0.85 * residual["affine"]:
        model = "projective"
    coeff = fit(x, y, model == "projective")
    err = np.abs(evaluate(x, coeff) - y)
    if max(err) > 0.035 * mm or (len(x) > 3 and residual[model] > 0.08 * mm):
        raise ValueError("Inconsistent anchors. Check for skipped ticks or retake.")
    ref.update(
        model=model,
        coeff=coeff.tolist(),
        loo_rmse_mm=residual.get(model),
        fit_max_mm=float(max(err)),
        method="multi",
    )
    return ref


def plane(points, width, height):
    p = np.array(points, np.float32)
    if (
        p.shape != (4, 2)
        or not np.isfinite(p).all()
        or not np.isfinite([width, height]).all()
        or min(width, height) <= 0
        or not cv2.isContourConvex(p)
    ):
        raise ValueError("Select four corners around the rectangle in order.")
    edges = np.roll(p, -1, axis=0) - p
    lengths = np.linalg.norm(edges, axis=1)
    if min(lengths) < 20 or cv2.contourArea(p) < 0.05 * max(lengths) ** 2:
        raise ValueError("Reference too small or oblique.")
    dest = np.array([[0, 0], [width, 0], [width, height], [0, height]], np.float32)
    H = cv2.getPerspectiveTransform(p, dest)
    if np.linalg.cond(H) > 1e10:
        raise ValueError("Degenerate plane.")
    return dict(
        method="plane",
        marks=points,
        points=points[:2],
        mm=width,
        height_mm=height,
        H=H.tolist(),
        px_mm=float(lengths[0] / width),
    )


def compute(points, ref):
    if len(points) != 2:
        raise ValueError("Exactly two endpoints required.")
    q = np.array(points, float)
    flags = []
    if ref["method"] == "camera_plane":
        H = np.asarray(ref["H"])
        p = np.c_[q, [1, 1]] @ H.T
        if np.min(p[:, 2]) <= 0:
            raise ValueError("Outside projection domain.")
        xy = p[:, :2] / p[:, 2, None]
        flags = ["estimated_plane"]
        if np.min(xy[:, 0]) < 0 or np.max(xy[:, 0]) > ref["mm"]:
            flags.append("outside_marks")
        return dict(mm=math.dist(*xy), warnings=flags, metric="camera_plane")
    if ref["method"] == "plane":
        H = np.array(ref["H"])
        xy = np.column_stack((q, [1, 1])) @ H.T
        denom = np.array(ref["marks"]) @ H[2, :2] + H[2, 2]
        if np.min(xy[:, 2] / np.median(denom)) < 0.25:
            raise ValueError("Outside projection domain.")
        xy = xy[:, :2] / xy[:, 2, None]
        if np.any(xy < -0.001) or np.any(
            xy > [ref["mm"] + 0.001, ref["height_mm"] + 0.001]
        ):
            flags.append("outside_plane")
        return dict(mm=math.dist(*xy), warnings=flags, metric="planar")
    if "coeff" not in ref:
        return dict(**legacy_compute(points, ref), metric="uniform")
    p = np.array(ref["marks"])
    v = p[-1] - p[0]
    u = v / np.linalg.norm(v)
    x = (q - p[0]) @ v / (v @ v)
    cross = (q - p[0]) @ [-u[1], u[0]]
    low, high = ref.get("valid_range", [0, 1])
    if min(x) < low - 1e-6 or max(x) > high + 1e-6:
        flags.append("outside_marks")
    if abs(np.diff(cross)[0]) > 0.1 * math.dist(*q):
        flags.append("off_axis")
    if max(abs(cross)) / ref["px_mm"] > ref["interval_mm"] * 0.4:
        flags.append("far_from_ruler")
    if ref["variation_pct"] > 3:
        flags.append("scale_drift")
    if len(p) == 3:
        flags.append("only_three_marks")
    projected = evaluate(x, ref["coeff"])
    old = legacy_compute(points, ref)["mm"]
    dist = abs(float(np.diff(projected)[0]))
    return dict(
        mm=dist, warnings=flags, metric="axial", model_difference_mm=abs(old - dist)
    )


def snap(im, points):
    # Local normal profiles averaged across a narrow strip, then quadratic peak interpolation.
    a, b = np.array(points, float)
    span = np.linalg.norm(b - a)
    if span < 20:
        raise ValueError("Segment too short for snapping.")
    u = (b - a) / span
    v = np.array([-u[1], u[0]])
    r = min(16, int(span * 0.14))
    t = np.arange(-r - 3, r + 4)
    results = []
    quality = []
    for center in (a, b):
        grid = center + t[None, :, None] * u + np.arange(-5, 6)[:, None, None] * v
        if np.any(grid < 0) or np.any(grid >= np.array(im.shape[1::-1]) - 1):
            raise ValueError("Too close to image boundary.")
        patch = cv2.remap(im, grid.astype(np.float32), None, cv2.INTER_LINEAR)
        g = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY).astype(np.float32)
        g = cv2.GaussianBlur(g, (5, 1), 1)
        d = np.gradient(g, axis=1)
        grad = abs(np.median(d, axis=0))
        candidates = np.where(
            (grad >= np.roll(grad, 1)) & (grad > np.roll(grad, -1)) & (abs(t) <= r)
        )[0]
        if len(candidates) == 0:
            raise ValueError("No clear edge near selection.")
        score = grad[candidates] / (1 + (t[candidates] / r) ** 2)
        j = candidates[score.argmax()]
        if (
            grad[j] < 4
            or (len(score) > 1 and sorted(score)[-2] > 0.78 * max(score))
            or np.std(np.argmax(abs(d[:, j - 2 : j + 3]), axis=1)) > 1.35
        ):
            raise ValueError("Weak or ambiguous edge. Zoom and pick manually.")
        L, M, R = grad[j - 1 : j + 2]
        delta = 0.5 * (L - R) / (L - 2 * M + R)
        results.append((center + (t[j] + delta) * u).tolist())
        quality.append(dict(shift_px=float(t[j] + delta), gradient=float(M)))
    return results, quality
