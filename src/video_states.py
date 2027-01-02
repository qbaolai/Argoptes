"""Discrete observations of a single identified object's planar envelope.

State labels belong to one receipt and describe measurements only. They say
nothing about hidden motion during an absence, joint type or physical stops.
"""

import itertools
from collections import defaultdict
from math import isfinite
from statistics import median

from video_history import needs_review

AXES = ("length", "width")
SAME_MM = 0.5
SEPARATE_MM = 1.0


def _episode(a):
    row = {
        "appearance": a["id"],
        "first": a["first"],
        "last": a["last"],
        "state": None,
        "frames": [],
        "reason": None,
        "geometry": a.get("geometry"),
    }
    if needs_review(a) or a.get("identity") not in ("physical_tag", "reviewed"):
        row["reason"] = "identity"
        return row
    measurements = defaultdict(dict)
    for r in a.get("conditional_observations", []):
        key = r["feature"]
        if (
            key not in AXES
            or not r.get("conditional")
            or r.get("unit") != "mm"
            or r.get("scope") != "verified_plane"
        ):
            continue
        frame = r["frame"]
        if (
            not (a["first"] <= frame <= a["last"])
            or key in measurements[frame]
            or r.get("appearance", a["id"]) != a["id"]
            or not isfinite(r["value"])
            or r["value"] <= 0
        ):
            row["reason"] = "conflict"
            return row
        measurements[frame][key] = r["value"]
    frames = sorted(f for f, pair in measurements.items() if len(pair) == 2)
    row["frames"] = frames
    if len(frames) < 3:
        row["reason"] = "few_frames"
        return row
    for key in AXES:
        values = [measurements[f][key] for f in frames]
        row[key + "_mm"] = float(median(values))
        row[key + "_spread_mm"] = float(max(values) - min(values))
    if row["length_mm"] < row["width_mm"] or any(
        row[key + "_spread_mm"] > SAME_MM for key in AXES
    ):
        row["reason"] = "unstable"
    return row


def _distance(a, b):
    return max(abs(a[key + "_mm"] - b[key + "_mm"]) for key in AXES)


def _components(rows):
    """Reject connected chains whose endpoints are not close enough to pool."""
    remaining = {i for i, r in enumerate(rows) if not r["reason"]}
    while remaining:
        start = min(remaining)
        remaining.remove(start)
        group = [rows[start]]
        for current in group:
            near = {i for i in remaining if _distance(current, rows[i]) <= SEPARATE_MM}
            remaining -= near
            group.extend(rows[i] for i in sorted(near))
        yield sorted(group, key=lambda r: r["first"])


def aggregate(appearances):
    """Summarize stable intervals without interpolating over unobserved states."""
    ordered = sorted(appearances, key=lambda a: a["first"])
    if any(a["last"] >= b["first"] for a, b in itertools.pairwise(ordered)):
        raise ValueError("Cannot infer configurations from overlapping appearances")
    rows = [_episode(a) for a in ordered]
    groups = []
    for group in _components(rows):
        if any(
            _distance(a, b) > SAME_MM for j, a in enumerate(group) for b in group[:j]
        ):
            for r in group:
                r["reason"] = "ambiguous"
            continue
        sid = f"S{len(groups) + 1:02}"
        for r in group:
            r["state"] = sid
        groups.append(
            {
                "id": sid,
                "appearances": [r["appearance"] for r in group],
                "length_mm": median(r["length_mm"] for r in group),
                "width_mm": median(r["width_mm"] for r in group),
            }
        )
    deltas = []
    for a, b in itertools.pairwise(rows):
        if not a["state"] or not b["state"] or a["state"] == b["state"]:
            continue
        deltas.append(
            {
                "from": a["state"],
                "to": b["state"],
                "from_appearance": a["appearance"],
                "to_appearance": b["appearance"],
                "length_delta_mm": b["length_mm"] - a["length_mm"],
                "width_delta_mm": b["width_mm"] - a["width_mm"],
                "observed_continuously": False,
            }
        )
    widths = [r["width_mm"] for r in rows if r["state"]]
    shared = (
        median(widths)
        if len(groups) > 1 and max(widths) - min(widths) <= SAME_MM
        else None
    )
    return {
        "scope": "observed_planar_envelopes",
        "sequence": rows,
        "states": groups,
        "changes": deltas,
        "common_width_mm": shared,
        "rules": {"min_pairs": 3, "pool_mm": SAME_MM, "separate_above_mm": SEPARATE_MM},
        "physical_stops": None,
        "current_state": None,
        "cad_write": False,
        "independent_physical_validation": False,
    }
