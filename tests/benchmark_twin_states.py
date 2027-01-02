"""Check geometry-state aggregation without decoding or modifying any video.

Run without arguments for generated controls. Opt in to frozen replay with
    python -B tests/benchmark_twin_states.py --replay <holdout-run-folder>
The replay writes a new sibling states-*/report.json. It checks the archived
24-session protocol, evidence and tracks before passing only the per-product
appearance lists to aggregate(). These previously scored simulated sessions
are a replay, not a new blind test or physical validation. No semantic label
is requested from the algorithm. Distinct labels mean distinct envelopes.
"""

import argparse
import hashlib
import json
import math
import random
import sys
import tempfile
from collections import Counter
from copy import deepcopy
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import video_states

LIMIT = 0.5
AXES = ("length", "width")
PROTOCOL_SHA = "bc2f522905bb7be1b91780d5d7e9078b4ab795017311dddfebab33e468108881"


def load(path, expected=None):
    raw = path.read_bytes()
    if expected and hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"Changed archive file {path}")
    return json.loads(raw)


def summarize(apps):
    data = deepcopy(apps)
    result = video_states.aggregate(data)
    json.dumps(result, allow_nan=False)
    assert data == apps, "Aggregation mutated source records"
    return result


def fixture(index, length, width, defect=None):
    """Known, symmetric noise gives an exact central value independent of the estimator."""
    first = 11 * index + 1
    aid = f"A{index + 1:04}"
    rows = []
    for k, eps in enumerate((-0.06, 0.04, 0, -0.04, 0.06)):
        if defect == "absent" or (defect == "two" and k > 1):
            continue
        frame = first + k
        for name, value in zip(AXES, (length + eps, width - eps)):
            if defect == "disjoint" and (name == "length") != (k < 3):
                continue
            if defect == "spread" and k == 4 and name == "width":
                value += 0.9
            rows.append(
                {
                    "frame": frame,
                    "time_s": frame / 25,
                    "appearance": aid,
                    "product": "Product_001",
                    "feature": name,
                    "value": value,
                    "unit": "mm",
                    "scope": "verified_plane",
                    "conditional": True,
                    "sensitivity_mm": 0.27,
                    "holdout_mm": 0.09,
                    "source": f"Views/{frame:08}.png",
                }
            )
    return {
        "id": aid,
        "first": first,
        "last": first + 4,
        "start_s": first / 25,
        "end_s": (first + 5) / 25,
        "identity": "physical_tag",
        "possible_same": [],
        "joins": [],
        "warnings": [],
        "detected_frames": 5,
        "conditional_observations": rows,
    }


def controls():
    # Expected equivalence classes are specified by construction, not clustered
    # from observations. '-' requires an explicit gap in the state chronology.
    cases = {
        "return_after_two": (
            "ABACB",
            [(0, 0), (12, 0), (0.25, 0.125), (25, -0.125), (11.875, 0)],
        ),
        "width_only": ("ABAB", [(0, 0), (0, 4), (0.125, 0.25), (0, 4.125)]),
        "same_at_boundary": ("AAA", [(0, 0), (0.5, 0.25), (0.25, 0.5)]),
        "ambiguous_length": ("--B", [(0, 0), (0.75, 0), (12, 0)]),
        "ambiguous_width": ("--", [(0, 0), (0, 1)]),
        "no_transitive_chain": ("---", [(0, 0), (0.375, 0), (0.75, 0)]),
        "gap_then_return": ("A-BA", [(0, 0), (6, 0, "absent"), (14, 0), (0.125, 0)]),
        "sparse_and_unpaired": (
            "A--B",
            [(0, 0), (6, 0, "two"), (9, 0, "disjoint"), (12, 0)],
        ),
        "unstable": ("A-B", [(0, 0), (8, 0, "spread"), (14, 0)]),
        "all_missing": ("--", [(0, 0, "absent"), (14, 0, "absent")]),
    }
    rng = random.Random(214304)
    outcomes = {}
    for name, (labels, offsets) in cases.items():
        length, width = rng.randrange(55, 70), rng.randrange(21, 32)
        specs = [(length + x, width + y, *bad) for x, y, *bad in offsets]
        apps = [fixture(i, *spec) for i, spec in enumerate(specs)]
        supplied = apps.copy()
        rng.shuffle(supplied)
        result = summarize(supplied)
        states = result["states"]
        order = result["sequence"]
        assert [r["appearance"] for r in order] == [a["id"] for a in apps], name
        # Compare partitions irrespective of the algorithm's state ID naming.
        mapping = {}
        for label, event in zip(labels, order):
            sid = event["state"]
            if label == "-":
                assert sid is None and event["reason"] is not None, name
            else:
                assert sid is not None and mapping.setdefault(label, sid) == sid, name
        assert len(set(mapping.values())) == len(mapping) == len(states), name
        for label, sid in mapping.items():
            state = next(s for s in states if s["id"] == sid)
            idx = [i for i, l in enumerate(labels) if l == label]
            assert state["appearances"] == [apps[i]["id"] for i in idx], name
            for j, axis in enumerate(AXES):
                assert (
                    abs(state[f"{axis}_mm"] - median(specs[i][j] for i in idx)) <= LIMIT
                ), name
        if name == "return_after_two":
            assert abs(result["common_width_mm"] - width) <= LIMIT, name
        elif len(mapping) < 2 or name == "width_only":
            assert result["common_width_mm"] is None, name
        edges = [
            i
            for i in range(1, len(labels))
            if "-" not in labels[i - 1 : i + 1] and labels[i] != labels[i - 1]
        ]
        assert len(result["changes"]) == len(edges), name
        for i, change in zip(edges, result["changes"]):
            assert (change["from"], change["to"]) == (
                mapping[labels[i - 1]],
                mapping[labels[i]],
            ), name
            assert (change["from_appearance"], change["to_appearance"]) == (
                apps[i - 1]["id"],
                apps[i]["id"],
            ), name
            assert change["observed_continuously"] is False, name
            for j, axis in enumerate(AXES):
                expected = specs[i][j] - specs[i - 1][j]
                assert math.isclose(
                    change[f"{axis}_delta_mm"], expected, abs_tol=1e-6
                ), name
        outcomes[name] = {
            "expected": labels,
            "states": len(states),
            "changes": len(edges),
        }
    return outcomes


def archive(root):
    report = load(root / "report.json")
    plan = load(root / "protocol.json", PROTOCOL_SHA)
    assert report["protocol_sha256"] == PROTOCOL_SHA and plan["cohort"] == "holdout"
    assert len(report["sessions"]) == len(plan["specs"]) == 24
    for i, (receipt, spec) in enumerate(zip(report["sessions"], plan["specs"]), 1):
        assert receipt["session"] == i and receipt["seed"] == spec["seed"]
        path = root / f"session_{i:02}" / Path(receipt["report"]).parent.name
        evidence = load(path / "evidence.json", receipt["report_sha256"])
        scan = load(path / "tracks.json", evidence["tracks_sha256"])
        tags = {s["id"]: s["tag"] for s in scan["segments"] if not s.get("exclude")}
        assert len(tags) == 4 and len(evidence["products"]) == 3
        seen = set()
        for product in evidence["products"]:
            apps = product["appearances"]
            tag = tags[apps[0]["id"]]
            episodes = [e for e in spec["episodes"] if e["tag"] == tag]
            assert len(episodes) == len(apps) and tag not in seen
            seen.add(tag)
            for a, episode in zip(apps, episodes):
                first = episode["episode"] * plan["span"]
                assert tags[a["id"]] == tag and a["identity"] == "physical_tag"
                assert (a["first"], a["last"]) == (first, first + plan["span"] - 1)
            yield i, product, episodes


def paired_frames(app):
    counts = Counter(
        (r["frame"], r["feature"])
        for r in app["conditional_observations"]
        if r["unit"] == "mm" and r["scope"] == "verified_plane" and r["conditional"]
    )
    return sum(
        all(counts[i, key] == 1 for key in AXES)
        for i in range(app["first"], app["last"] + 1)
    )


def score_product(index, product, episodes, counts, errors):
    apps = product["appearances"]
    repeat = len(apps) == 2
    observed = summarize(apps)
    states = {s["id"]: s for s in observed["states"]}
    by_appearance = {e["appearance"]: e for e in observed["sequence"]}
    expected_order = [(a["id"], a["first"], a["last"]) for a in apps]
    actual_order = [
        (e["appearance"], e["first"], e["last"]) for e in observed["sequence"]
    ]
    chronological = actual_order == expected_order
    counts["products"] += 1
    counts["chronological_products"] += chronological
    counts["states_returned"] += len(states)
    issues, sequence, ids = [], [], []
    if not chronological:
        issues.append("chronology")
    if len(states) != len(observed["states"]):
        issues.append("duplicate_state_id")
    for app, exp in zip(apps, episodes):
        aid = app["id"]
        event = by_appearance.get(aid, {})
        sid = event.get("state")
        ids.append(sid)
        state = states.get(sid)
        pairs = paired_frames(app)
        usable = exp["calibrated"] and pairs >= 3
        counts["intervals"] += 1
        counts["eligible_intervals"] += usable
        counts["missing_states"] += sid is None
        if repeat:
            counts["return_intervals"] += 1
            counts["return_intervals_missing"] += sid is None
        if not usable:
            counts["ineligible_intervals"] += 1
            counts["abstained_ineligible"] += sid is None and bool(event.get("reason"))
            if not exp["calibrated"]:
                counts["no_reference_intervals"] += 1
                counts["abstained_no_reference"] += sid is None and bool(
                    event.get("reason")
                )
            if sid is not None or not event.get("reason"):
                issues.append(f"{aid}: unsupported state or unexplained gap")
        elif not state:
            issues.append(f"{aid}: missing state")
        record = {
            "appearance": aid,
            "truth": exp["state"],
            "pairs": pairs,
            "eligible": usable,
            "length_mm": exp["length"],
            "width_mm": exp["width"],
            "state": sid,
            "reason": event.get("reason"),
        }
        if state:
            # The frozen recording has distinct states for every appearance of this tag.
            if state["appearances"] != [aid]:
                issues.append(f"{aid}: unexpected state membership")
            else:
                diff = {k: state[k + "_mm"] - exp[k] for k in AXES}
                record["signed_error_mm"] = diff
                for axis, d in diff.items():
                    errors["state_" + axis].append(abs(d))
                good = all(abs(d) <= LIMIT for d in diff.values())
                counts["state_dimensions_correct"] += good
                if not good:
                    issues.append(f"{aid}: over limit")
        sequence.append(record)

    counts["unexpected_states"] += len(set(states) - set(ids))
    if set(states) - set(ids):
        issues.append("state without source")
    fully_eligible = repeat and all(x["eligible"] for x in sequence)
    changes = observed["changes"]
    common = observed["common_width_mm"]
    if not fully_eligible:
        counts["unsupported_changes"] += len(changes)
        counts["unsupported_common_width"] += common is not None
        if changes or common is not None:
            issues.append("inferred change or common width without two usable states")
    errors_here = {}
    if repeat:
        a, b = episodes
        assert (
            a["state"] == "closed"
            and b["state"] == "extended"
            and a["width"] == b["width"]
        )
        counts["return_products"] += 1
        counts["eligible_return_products"] += fully_eligible
        separate = (
            chronological
            and None not in ids
            and len(set(ids)) == len(states) == 2
            and all(
                states.get(sid, {}).get("appearances") == [app["id"]]
                for app, sid in zip(apps, ids)
            )
        )
        ordered = separate and states[ids[0]]["length_mm"] < states[ids[1]]["length_mm"]
        counts["separated_in_length_order"] += ordered
        if fully_eligible and not ordered:
            issues.append("failed to separate closed and extended")
        if fully_eligible and (len(changes) != 1 or common is None):
            issues.append("missing change or shared width")
        if ordered and fully_eligible:
            if common is not None:
                errors_here["common_width"] = common - a["width"]
            if len(changes) == 1:
                change = changes[0]
                linked = (
                    change["from"] == ids[0]
                    and change["to"] == ids[1]
                    and change["from_appearance"] == apps[0]["id"]
                    and change["to_appearance"] == apps[1]["id"]
                    and change["observed_continuously"] is False
                )
                if linked:
                    for axis in AXES:
                        errors_here[axis + "_delta"] = change[axis + "_delta_mm"] - (
                            b[axis] - a[axis]
                        )
                else:
                    issues.append("change chronology or provenance")
            for key, diff in errors_here.items():
                errors[key].append(abs(diff))
                counts[key + "_correct"] += abs(diff) <= LIMIT
                if abs(diff) > LIMIT:
                    issues.append(f"{key}: over limit")
        counts["fully_correct_pairs"] += len(errors_here) == 3 and not issues
    return {
        "session": index,
        "product": product["id"],
        "tag": episodes[0]["tag"],
        "sequence": sequence,
        "signed_error_mm": errors_here,
        "issues": issues,
        "result": observed,
    }


def replay(root, checks):
    counts = Counter()
    errors = {
        k: []
        for k in (
            "state_length",
            "state_width",
            "length_delta",
            "width_delta",
            "common_width",
        )
    }
    records = [
        score_product(i, p, truth, counts, errors) for i, p, truth in archive(root)
    ]
    assert counts["products"] == 72 and counts["intervals"] == 96
    assert counts["return_products"] == 24 and counts["return_intervals"] == 48
    assert counts["no_reference_intervals"] == 12
    counts["issues"] = sum(len(record["issues"]) for record in records)
    absolute = {
        k: {"n": len(x), "mean": sum(x) / len(x), "maximum": max(x)} if x else None
        for k, x in errors.items()
    }
    report = {
        "source": str(root),
        "protocol_sha256": PROTOCOL_SHA,
        "implementation_sha256": hashlib.sha256(
            Path(video_states.__file__).read_bytes()
        ).hexdigest(),
        "limit_mm": LIMIT,
        "controls": checks,
        "counts": counts,
        "absolute_errors_mm": absolute,
        "interpretation": [
            "The denominator includes all 24 returning products and all 48 appearances of those products.",
            "Missing states include justified abstentions. Eligibility requires a calibrated interval and three paired frames.",
            "Errors compare only linked returned observations to known dimensions; change signs follow the frame order.",
            "Synthetic planar envelope replay. No semantic state classification or continuous motion between views.",
        ],
    }
    folder = Path(tempfile.mkdtemp(prefix="states-", dir=root.parent))
    print(folder, json.dumps(counts), json.dumps(absolute), flush=True)
    (folder / "report.json").write_text(
        json.dumps(dict(**report, products=records), allow_nan=False, indent=2),
        encoding="utf8",
    )
    assert not counts["issues"], f"Inspect {folder / 'report.json'}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--replay", type=Path, help="Read the original frozen session folder"
    )
    args = parser.parse_args()
    checks = controls()
    print("PASS", len(checks), "generated state controls")
    if args.replay is not None:
        root = args.replay.resolve(strict=True)
        if root.drive.upper() == "C:":
            parser.error("Use a video workspace outside the system drive")
        replay(root, checks)
