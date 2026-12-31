"""Compare candidates on fitting views, then check a frozen choice on holdouts."""

import math


def differences(base, row):
    metrics = {
        key: row[key] - base[key] for key in ("mean_px", "p95_px", "peak_px", "iou")
    }
    worse = [k for k, v in metrics.items() if (v > 0.01 if k != "iou" else v < -0.0001)]
    worse.extend(
        "landmark/" + k
        for k, v in row["landmarks_px"].items()
        if v > base["landmarks_px"][k] + 0.01
    )
    return metrics, worse


def review(rows, options):
    summaries = []
    fit = [r for r in rows if not r["holdout"]]
    hold = [r for r in rows if r["holdout"]]
    limit = options.get("max_p95_px")
    if limit is not None and (
        type(limit) not in (float, int) or not math.isfinite(limit) or limit <= 0
    ):
        raise ValueError("Use a positive finite max_p95_px")
    for j in range(len(rows[0]["history"])):
        regressions = []
        breaches = []
        for view in rows:
            h = view["history"]
            delta, worse = differences(h[0], h[j])
            h[j]["delta_from_baseline"] = delta
            if worse:
                regressions.append(dict(view=view["id"], metrics=worse))
            if limit is not None and h[j]["p95_px"] > limit:
                breaches.append(view["id"])
        score = sum(r["history"][j]["mean_px"] for r in fit) / len(fit) if fit else None
        summaries.append(
            dict(
                revision=j,
                fit_mean_px=score,
                regressions=regressions,
                above_limit=breaches,
            )
        )
    fit_ids = {v["id"] for v in fit}
    eligible = [
        s for s in summaries if not any(r["view"] in fit_ids for r in s["regressions"])
    ]
    selected = min(eligible, key=lambda s: s["fit_mean_px"]) if fit else None
    reasons = []
    if not fit:
        reasons.append("No fitting views")
    if not hold:
        reasons.append("No holdout")
    if limit is None:
        reasons.append("No P95 limit")
    if selected:
        if selected["regressions"]:
            reasons.append("Holdout regression")
        if selected["above_limit"]:
            reasons.append("P95 limit exceeded")
    return dict(
        revisions=summaries,
        selected_revision=selected["revision"] if selected else None,
        status="review" if reasons else "projection_checks_passed",
        reasons=reasons,
    )
