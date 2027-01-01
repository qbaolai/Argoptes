"""Optional full-ring hypothesis from already observed planar centers in mm."""

import numpy as np


def infer_layout(features, limit_mm):
    """Check one full regular polygon, retaining every observed center.

    After sorting in the supplied XY frame, z[j] = c + a * exp(2πij/n).
    c and a are a translation and a complex scale (rotation and radius).
    No data point is removed to improve the final result.
    """

    def unresolved(reason, **diagnostics):
        return {"status": "unresolved", "reason": reason, **diagnostics}

    if not isinstance(features, (list, tuple)) or not 5 <= len(features) <= 128:
        return unresolved("NEED_5_TO_128_CENTERS")
    try:
        if isinstance(limit_mm, bool) or not 0 < float(limit_mm) <= 100:
            return unresolved("INVALID_LIMIT")
        ids = [row["id"] for row in features]
        xy = np.array([row["center_mm"] for row in features], float)
        diam = np.array([row["diameter_mm"] for row in features], float)
    except (KeyError, ValueError, TypeError, OverflowError):
        return unresolved("INVALID_DATA")
    n = len(ids)
    if not (all(isinstance(i, str) and i.strip() for i in ids) and len(set(ids)) == n):
        return unresolved("INVALID_OR_REPEATED_ID")
    if not (
        xy.shape == (n, 2)
        and diam.shape == (n,)
        and np.all(abs(xy) < 1e6)
        and np.all((diam > 0) & (diam < 1e6))
    ):
        return unresolved("INVALID_GEOMETRY")
    z = xy[:, 0] + 1j * xy[:, 1]
    dist = abs(z[:, None] - z)
    i, j = np.triu_indices(n, 1)
    if np.any(dist[i, j] <= np.maximum((diam[i] + diam[j]) / 2, 1e-6)):
        return unresolved("OVERLAPPING_OR_DUPLICATE_CENTERS")

    c = z.mean()
    zz = z - c
    radius = np.mean(abs(zz))
    if np.min(abs(zz)) < 0.8 * radius or np.max(abs(zz)) > 1.2 * radius:
        return unresolved("INCONSISTENT_RADII")
    angles = np.angle(zz)
    order = np.argsort(angles)
    pitch = 2 * np.pi / n
    gaps = np.diff(np.r_[angles[order], angles[order[0]] + 2 * np.pi])
    if np.max(abs(gaps - pitch)) > 0.12 * pitch:
        return unresolved("UNEQUAL_GAPS_OR_PARTIAL_ARC")

    # The two design columns are orthogonal on a full regular ring.
    u = np.exp(1j * np.arange(n) * pitch)
    a = np.mean(zz[order] * u.conj())
    radius = float(abs(a))
    if radius < 1e-6:
        return unresolved("DEGENERATE_RADIUS")
    fitted = c + a * u
    err = abs(z[order] - fitted)
    chord = float(2 * radius * np.sin(pitch / 2))
    # An arbitrarily large caller threshold cannot force a ring hypothesis.
    gate = min(float(limit_mm), radius * 0.01, chord * 0.03)
    # Each row of the fixed assignment has leverage 2/n. The exact
    # leave-one-out prediction residual is e/(1-h) in complex linear LS.
    loo = err / (1 - 2 / n)
    info = {
        "max_error_mm": float(max(err)),
        "max_loo_mm": float(max(loo)),
        "effective_limit_mm": gate,
    }
    if max(loo) > gate:
        return unresolved("PREDICTION_ERROR", **info)
    # Counter-rotating component of a linear deformation of a regular
    # polygon. Reject a coherent elliptical tendency even inside the gate.
    opposite = abs(np.mean(zz[order] * u))
    if opposite > max(0.002 * radius, 0.68 * np.sqrt(np.mean(err**2))):
        return unresolved("ELLIPTICAL_TREND", **info)

    # Canonical phase in [0, pitch). IDs always follow the observed points.
    phase = float(np.mod(np.angle(a), pitch))
    if abs(phase - pitch) < 1e-12:
        phase = 0.0
    start = int(np.argmin(abs(a * u - radius * np.exp(1j * phase))))
    sequence = np.roll(np.arange(n), -start)
    stations = [
        {
            "id": ids[order[k]],
            "expected_mm": [float(fitted[k].real), float(fitted[k].imag)],
            "error_mm": float(err[k]),
            "loo_error_mm": float(loo[k]),
        }
        for k in sequence
    ]
    return {
        "status": "candidate",
        "reason": "OBSERVED_FULL_RING",
        "center_mm": [float(c.real), float(c.imag)],
        "pcd_mm": 2 * radius,
        "station_count": n,
        "phase_deg": float(np.degrees(phase)),
        "pitch_deg": 360 / n,
        "ordered_ids": [s["id"] for s in stations],
        "stations": stations,
        "scope": "Observed centers only. Verify design intent, scale and any unobserved stations separately.",
        **info,
    }
