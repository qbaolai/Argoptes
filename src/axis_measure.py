"""Conditional measurements along a ruler. Coordinates are scalar image projections."""

import numpy as np
from precision import fit, evaluate


def measure(view):
    ticks = np.asarray(view["ticks"], float)
    ends = np.asarray(view["ends"], float)
    step = float(view["step_mm"])
    if (
        ticks.ndim != 1
        or len(ticks) < 3
        or ends.shape != (2,)
        or not np.isfinite(np.r_[ticks, ends, step]).all()
        or step <= 0
        or not (np.all(np.diff(ticks) > 0) or np.all(np.diff(ticks) < 0))
    ):
        raise ValueError(
            "Expected ordered consecutive ticks, positive pitch and two endpoints"
        )
    span = ticks[-1] - ticks[0]
    x = (ticks - ticks[0]) / span
    y = np.arange(len(x)) * step
    u = (ends - ticks[0]) / span
    outside = float(max(0, -min(u), max(u) - 1))
    scores = []
    for projective in [False, True] if len(x) >= 5 else [False]:
        errors = []
        for i in range(len(x)):
            keep = np.arange(len(x)) != i
            errors.append(evaluate(x[i], fit(x[keep], y[keep], projective)) - y[i])
        scores.append(float(np.linalg.norm(errors) / np.sqrt(len(errors))))
    use = len(scores) == 2 and scores[1] + 1e-8 < 0.85 * scores[0] and outside <= 0.25
    if scores[int(use)] > 0.08 * step:
        raise ValueError("Check tick spacing or missing divisions")
    coeff = fit(x, y, use)
    a, b = evaluate(u, coeff)
    # A known datum on the same support avoids a near-side silhouette endpoint.
    datum = view.get("support_mm_from_first_tick")
    if datum is not None:
        if not np.isfinite(datum) or not -step <= datum <= y[-1] + step:
            raise ValueError("Unsupported datum")
        b = datum
    ratio = float(view.get("depth_ratio", 1))
    if not np.isfinite(ratio) or ratio <= 0 or (datum is not None and ratio != 1):
        raise ValueError("Depth ratio requires free endpoints in parallel planes")
    return dict(
        id=view["id"],
        baseline_mm=float(abs(np.diff(u)[0]) * y[-1]),
        projection_mm=float(abs(np.diff(evaluate(u, coeff))[0])),
        estimate_mm=float(abs(b - a) * ratio),
        model="projective" if use else "affine",
        tick_cv_mm=scores,
        extrapolation=outside,
        support=datum is not None,
    )


def combine(options, out=None):
    views = options["views"]
    if not views or len(set(v["id"] for v in views)) != len(views):
        raise ValueError("Supply distinct view IDs of one feature")
    rows = [measure(v) for v in views]
    values = np.array([r["estimate_mm"] for r in rows])
    center = float(np.median(values))
    # Sensitivity check only: two agreeing views can share a depth bias.
    pair = None
    if len(values) == 3:
        ordered = np.sort(values)
        gaps = np.diff(ordered)
        if max(gaps) > 3 * min(gaps):
            i = int(np.argmin(gaps))
            pair = float(np.mean(ordered[i : i + 2]))
    return dict(
        pair_check_mm=pair,
        status="review",
        observations=rows,
        median_mm=center,
        spread_mm=float(np.ptp(values)),
        omit_one_mm=[float(np.median(np.delete(values, i))) for i in range(len(values))]
        if len(values) > 1
        else [],
        issues=[
            "Conditional projection only. Check common depth, roll, datum and feature identity. Spread excludes systematic bias."
        ]
        + (
            ["Extrapolation exceeds 25% of ruler span"]
            if any(r["extrapolation"] > 0.25 for r in rows)
            else []
        ),
    )
