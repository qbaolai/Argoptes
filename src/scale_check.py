"""Ruler pitch diagnostics and numbered controls for one graduated edge."""

import math

import cv2 as cv
import numpy as np

from eyes10 import check, inside, points


def millimetres(value):
    check(
        type(value) in (float, int) and 0 < value < 1e7 and math.isfinite(value),
        "Positive finite millimetres required",
    )
    return float(value)


def row_hypotheses(rows):
    """Merge fragments and opposite tips of the same strip before counting rows."""
    result = []
    tracks = []
    for score, p, _, _, _, _, step in sorted(rows, key=lambda row: -row[0]):
        if tracks and (len(p) < 16 or score < 10):
            continue
        # The far ends of alternating short ticks can generate another row
        # at twice the pitch. Their ink still covers the original baseline.
        center = p[:, :2].mean(axis=0)
        # Hough angles are quantized. Refine before comparing remote fragments.
        delta = p[-1, :2] - p[0, :2]
        if np.linalg.norm(delta) < 1:
            continue
        normal = np.array([-delta[1], delta[0]]) / np.linalg.norm(delta)
        height = np.median(np.linalg.norm(p[:, 2:4], axis=1))
        for other, other_n, other_h, other_step in tracks:
            if abs(normal @ other_n) < 0.985:
                continue
            offset = center - other
            margin = max(4, 0.60 * min(step, other_step))
            gap = min(abs(offset @ normal), abs(offset @ other_n))
            if gap < margin:
                break
            if (
                normal @ other_n < 0
                and offset @ other_n > 0
                and gap <= max(height, other_h) + margin
            ):
                break
        else:
            tracks.append((center, normal, height, step))
            result.append(
                {
                    "a": p[0, :2].tolist(),
                    "b": p[-1, :2].tolist(),
                    "candidate_count": len(p),
                    "median_step_px": float(step),
                    "selected": len(tracks) == 1,
                }
            )
            if len(tracks) == 8:
                break
    return result


def midphase(im, cal):
    """Probe for faint, systematically skipped ticks. Never multiply results."""
    ticks = np.asarray(cal["ticks"])
    mask = np.isclose(np.diff(ticks[:, 2]), cal["tick_mm"])
    a = ticks[:-1, :2][mask]
    gap = np.diff(ticks[:, :2], axis=0)[mask]
    depth = np.linalg.norm(gap, axis=1)
    if len(gap) < 12 or np.median(depth) < 9:
        return {"state": "insufficient", "intervals": len(gap)}
    normal = np.asarray(cal["normal"])
    samples = (
        a[:, None]
        + normal * depth[:, None, None] * np.linspace(0.20, 0.55, 7)[None, :, None]
    )

    def at(phase):
        xy = samples + phase * gap[:, None]
        band = cv.remap(
            im, xy.astype("f"), None, cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE
        )
        return cv.cvtColor(band, cv.COLOR_BGR2GRAY).mean(axis=1)

    sides = 0.5 * (at(0.27) + at(0.73))
    polarity = np.sign(np.median(0.5 * (at(0) + at(1)) - sides))
    difference = polarity * (at(0.5) - sides)
    support = np.mean(difference > 4)
    contrast = np.median(difference)
    return {
        "state": "suspect" if support >= 0.7 and contrast >= 6 else "no_signal",
        "intervals": len(gap),
        "support_fraction": float(support),
        "median_contrast": float(contrast),
    }


def span(cal, segment, shape, *, bootstrap=False):
    check(
        isinstance(segment, dict) and "a" in segment and "b" in segment,
        "Provide endpoints a and b",
    )
    pair = points([segment["a"], segment["b"]], 2, 2)
    inside(pair, shape[1], shape[0])
    uv = pair - cal["origin"]
    along = uv @ cal["direction"]
    table = cal["calibrated_axis_px"]
    check(
        # Before a scale is proposed there is no 3 mm bound in pixels.
        # All controls, including the first, are rechecked after scaling.
        bootstrap or np.max(abs(uv @ cal["normal"])) < 3 * cal["scale_px_per_mm"],
        "Measure on the graduated edge only",
    )
    check(
        along.min() >= table[0] and along.max() <= table[-1],
        "No extrapolation past ticks",
    )
    stations = np.interp(along, table, np.asarray(cal["ticks"])[:, 2])
    dist = float(abs(stations[0] - stations[1]))
    check(dist > 1e-9, "Endpoint projections coincide")
    return pair, stations, dist


def infer_pitch(cal, control, shape):
    # Unit pitch gives a station count. Refitting detection with the inferred
    # pitch would change the robust fit and invalidate the holdout.
    _, _, steps = span(cal, control, shape, bootstrap=True)
    check(steps >= 20 * 0.98, "Use at least 20 observed intervals to infer pitch")
    # Numbered endpoints are whole ticks. Count intervals rather than
    # absorbing subpixel picking noise into the pitch of the entire edge.
    cal["fit_intervals"] = round(steps)
    pitch = millimetres(control.get("mm")) / cal["fit_intervals"]
    check(0 < pitch < 100, "Implausible inferred tick pitch")
    cal["tick_mm"] = pitch
    cal["check_rms_mm"] *= pitch
    for k in ["scale_px_per_mm", "linear_scale_px_per_mm", "gradient"]:
        cal[k] /= pitch
    for t in cal["ticks"]:
        t[2] *= pitch


def decision(state, reason, action):
    return {
        "state": state,
        "reason": reason,
        "scope": "ruler_axis_only" if state == "conditional" else "none",
        "next": action,
    }


def assess(cal, controls, inferred, shape):
    results = []
    cal["numbered_spans"] = results
    cal["pitch_source"] = "first_numbered_span" if inferred else "provided"
    cal["independent_physical_validation"] = False
    if inferred:
        infer_pitch(cal, controls[0], shape)
    for i, control in enumerate(controls):
        _, stations, dist = span(cal, control, shape)
        mm = millimetres(control.get("mm"))
        item = {
            "role": "fit" if inferred and i == 0 else "check",
            "stations_mm": stations.tolist(),
            "nominal_mm": mm,
            "observed_mm": dist,
            "observed_over_nominal": dist / mm,
            "relative_error": dist / mm - 1,
            "observed_steps": dist / cal["tick_mm"],
        }
        results.append(item)
    if any(abs(c["relative_error"]) > 0.02 for c in results):
        return decision(
            "blocked",
            "SCALE_CONFLICT",
            "Confirm units and tick spacing against two printed numbers.",
        )
    if cal["midphase"]["state"] == "suspect":
        return decision(
            "blocked",
            "WEAK_HALF_TICKS",
            "Faint midpoints suggest missing ticks. Refocus or confirm a separate numbered scale.",
        )
    if len(cal["row_hypotheses"]) > 1:
        return decision(
            "ambiguous",
            "MULTIPLE_ROWS",
            "Crop to one graduated row with ruler_roi and check its printed units.",
        )
    if not results or inferred and len(results) < 2:
        return decision(
            "ambiguous",
            "NEED_NUMBERED_SPAN",
            "Read the difference between two numbered marks at least 20 steps apart.",
        )
    if any(
        c["observed_steps"] < 0.98 * 20
        or c["nominal_mm"] / cal["tick_mm"] < 20 - 1e-6
        and not inferred
        for c in results
    ):
        return decision(
            "blocked",
            "SHORT_CONTROL",
            "Use numbered controls spanning at least 20 intervals each.",
        )
    if inferred:
        if any(
            abs(c["observed_steps"] - round(c["observed_steps"])) > 0.25
            for c in results
        ):
            return decision(
                "blocked",
                "AMBIGUOUS_COUNT",
                "Select the center of each numbered tick or provide the pitch explicitly.",
            )
        lo, hi = sorted(results[0]["stations_mm"])
        if not any(
            max(t["stations_mm"]) < lo - cal["tick_mm"] * 0.5
            or min(t["stations_mm"]) > hi + cal["tick_mm"] * 0.5
            for t in results[1:]
        ):
            return decision(
                "blocked",
                "REUSED_CONTROL",
                "Reserve a separate numbered interval outside the fitted span.",
            )
    return decision(
        "conditional",
        "PITCH_PLAUSIBLE",
        "Inspect the overlay. The check covers one ruler axis only.",
    )


def check_query(cal, stations):
    if cal["decision"]["state"] != "conditional":
        return cal["decision"]["reason"]
    r = cal["tick_mm"] * 0.2
    for item in cal["numbered_spans"]:
        if np.min(abs(stations[:, None] - item["stations_mm"])) < r:
            return "REUSED_ENDPOINT"
    return "PITCH_PLAUSIBLE"
