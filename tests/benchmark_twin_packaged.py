"""Run a shipped executable on 24 fixed simulations or audit those exact captures.

Uses a new directory below ARGOPTES_MEDIA. No annotations or order reach the app.
The seed differs from the development and original holdout cohorts. This exercises
the same renderer and cannot validate physical accuracy.
"""

import argparse
import json
import os
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

import benchmark_twin_sessions as sessions
import benchmark_twin_states as states
import numpy as np

from video_history import receipt

SEED = 28031974


def stats(values):
    if values:
        return {
            "n": len(values),
            "mean": float(np.mean(values)),
            "p95": float(np.percentile(values, 95)),
            "maximum": max(values),
        }
    return None


def score(root, source, exe):
    specs = [sessions.protocol(SEED + 109 * i, i) for i in range(24)]
    plan = {
        "sessions": specs,
        "limit_mm": sessions.LIMIT,
        "span": sessions.SPAN,
        "options": sessions.OPTIONS,
        "exe_sha256": sessions.digest(exe),
    }
    sessions.save(root / "protocol.json", plan)
    if source != root and sessions.digest(source / "protocol.json") != sessions.digest(
        root / "protocol.json"
    ):
        raise ValueError("Protocol or executable differs from the saved cohort")
    counts, tally = Counter(), Counter()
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
    slots, rows = [], []
    for i, spec in enumerate(specs, 1):
        folder = root / f"session_{i:02}"
        folder.mkdir()
        # Independently regenerate both the annotation and rendered input on audit.
        path = folder / "recording.avi"
        truth = sessions.record(path, spec)
        sessions.save(folder / "truth.json", truth)
        saved = source / folder.name
        token = saved / f"capture_{i:02}.json"
        if source == root:
            data = dict(path=str(path), output=str(folder), **sessions.OPTIONS)
            proc = subprocess.run(
                [str(exe), "video_twin", "-"],
                input=json.dumps(data).encode(),
                stdout=subprocess.PIPE,
                check=True,
                timeout=180,
            )
            sessions.save(token, json.loads(proc.stdout))
        result = sessions.read(token)
        capture, evidence = receipt(result)
        assert capture.parent == saved and result["products"] == evidence["products"]
        assert evidence["metadata"]["sources"] == {
            str(saved / path.name): sessions.digest(path)
        }
        report = capture / "evidence.json"
        grade = sessions.evaluate(folder, truth, report)
        counts.update(grade)
        for slot in sessions.read(folder / "grades.json")["slots"]:
            for entry in slot["observations"]:
                if not set(entry["issues"]) - {"over_limit"}:
                    slots.append(entry["absolute_error_mm"])
        scan = sessions.read(capture / "tracks.json")
        tags = {s["id"]: s["tag"] for s in scan["segments"] if not s.get("exclude")}
        item = {
            "session": i,
            "grade": grade,
            "report": str(report),
            "sha256": result["sha256"],
            "source_sha256": sessions.digest(path),
            "products": [],
        }
        for product in result["products"]:
            tag = tags[product["appearances"][0]["id"]]
            episodes = [e for e in spec["episodes"] if e["tag"] == tag]
            row = states.score_product(i, product, episodes, tally, errors)
            assert row["result"] == product["envelope_model"]
            item["products"].append(row)
        rows.append(item)
        print(i, counts["passed"], tally["fully_correct_pairs"], flush=True)
    summary = {
        "captures": 24,
        "protocol_sha256": sessions.digest(root / "protocol.json"),
        "exe_sha256": plan["exe_sha256"],
        "counts": dict(counts),
        "state_counts": dict(tally),
        "slot_error_mm": stats(slots),
        "state_errors_mm": {k: stats(e) for k, e in errors.items()},
        "state_issues": sum(len(r["issues"]) for s in rows for r in s["products"]),
    }
    report = dict(**summary, results=rows)
    sessions.save(root / "report.json", report)
    print(root, summary)
    if source != root:
        assert sessions.read(source / "report.json") == report
    assert counts["expected_slots"] == 840 and counts["no_reference_frames"] == 60
    assert counts["identity_frames"] == 480 and counts["exact_segments"] == 96
    assert (
        not counts["no_reference_frames_released"]
        and not counts["unscaled_geometry_mm"]
    )
    assert not summary["state_issues"] and not counts["wrong_identity"]
    assert counts["passed"] >= 0.8 * counts["expected_slots"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--audit", type=Path, help="Read an existing packaged run")
    args = parser.parse_args()
    base = Path(os.environ["ARGOPTES_MEDIA"]).resolve(strict=True)
    if base.drive.upper() == "C:":
        parser.error("Use a video workspace outside the system drive")
    if args.audit and not args.audit.resolve(strict=True).is_relative_to(base):
        parser.error("Expected a saved cohort in the video workspace")
    space = base / "Argoptes" / "Twin" / "Sessions"
    space.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="packaged-", dir=space))
    os.environ.update(TEMP=str(run), TMP=str(run), ARGOPTES_DATA=str(run / "Data"))
    score(
        run, args.audit.resolve() if args.audit else run, args.exe.resolve(strict=True)
    )
