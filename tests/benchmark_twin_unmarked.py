"""Replay the multi-item simulation with plain objects, without identity labels."""

import argparse
import os
import sys
import tempfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import benchmark_twin_sessions as b
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from video_twin import Source, _scan


def plain(pose):
    return np.full(
        (pose["width"] * b.PPM, pose["length"] * b.PPM, 3), pose["bgr"], np.uint8
    )


def run(root, seed):
    counts = Counter()
    sessions = []
    for i in range(24):
        spec = b.protocol(seed + i * 109, i)
        path = root / f"plain-{i:02}.avi"
        with patch.object(b, "texture", plain):
            truth = b.record(path, spec)
        scan = _scan(Source({"path": str(path)}), {}, lambda *_: None)
        items = scan["segments"]
        counts["appearances"] += 4
        counts["sessions"] += 1
        counts["returned"] += len(items)
        counts["frames"] += len(truth)
        matched = {}
        for x in items:
            labels = {truth[r["frame"]]["episode"] for r in x["rows"]}
            counts["crossed"] += len(labels) > 1
            counts["localized"] += sum(
                b.iou(r["polygon"], truth[r["frame"]]["quad"]) >= 0.5 for r in x["rows"]
            )
            if len(labels) == 1:
                label = next(iter(labels))
                valid = (
                    x["first"] == label * b.SPAN
                    and x["last"] == (label + 1) * b.SPAN - 1
                )
                if valid:
                    matched[x["id"]] = label
        counts["exact"] += len(set(matched.values()))
        counts["exact_sessions"] += len(set(matched.values())) == len(items) == 4
        tags = [x["tag"] for x in spec["episodes"]]
        pairs = [
            (matched[r], matched[x["id"]])
            for x in items
            for r in x["possible_same"]
            if x["id"] in matched and r in matched
        ]
        counts["suggestions"] += len(pairs)
        counts["correct_return_suggestions"] += sum(
            tags[a] == tags[z] for a, z in pairs
        )
        sessions.append(
            {
                "file": path.name,
                "sha256": b.digest(path),
                "order": tags,
                "segments": [[s["id"], s["first"], s["last"]] for s in items],
                "suggested_pairs": pairs,
            }
        )
    b.save(root / "report.json", {"counts": dict(counts), "sessions": sessions})
    print(root, counts)


if __name__ == "__main__":
    base = Path(os.environ["ARGOPTES_MEDIA"]).resolve()
    if base.drive.upper() == "C:":
        raise ValueError("Set a video workspace outside the system drive")
    root = Path(tempfile.mkdtemp(prefix="plain-", dir=base))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=170429033)
    run(root, parser.parse_args().seed)
