"""Round trip a projected mechanism through detection, clip, model and state query."""

import json
import tempfile
from pathlib import Path

import cv2 as cv
import numpy as np
from verify_video_motion import projected_fixture

import video_frames as vf
import video_twin
from video_history import state


def check(root):
    samples, angle = projected_fixture()
    src = root / "rotor.avi"
    writer = cv.VideoWriter(str(src), cv.VideoWriter_fourcc(*"MJPG"), 30, (640, 490))
    try:
        assert writer.isOpened()
        for sample in samples:
            image = cv.copyMakeBorder(
                sample["image"],
                90,
                90,
                78,
                78,
                cv.BORDER_CONSTANT,
                value=(240, 240, 240),
            )
            writer.write(image)
    finally:
        writer.release()
    out = video_twin.analyze(
        {
            "path": str(src),
            "output": str(root),
            "board": False,
            "views_per_appearance": 4,
            "include_frames": [43],
        }
    )
    assert len(out["products"]) == 1
    (appearance,) = out["products"][0]["appearances"]
    assert (appearance["first"], appearance["last"]) == (0, 86)
    assert not appearance["conditional_observations"]
    motion = json.loads((Path(out["report"]).parent / appearance["motion"]).read_text())
    (trace,) = motion["projected_arcs"]
    assert trace["scope"] == "image_2d"
    errors = np.abs(np.array([s["value"] for s in trace["states"]]) - angle)
    assert np.max(errors) < 2
    receipt = {k: out[k] for k in ("report", "sha256", "manifest_sha256")}
    query = state({"receipt": receipt, "frame": 43})["products"][0]
    assert query["current_state"] is None
    assert abs(query["projected_arc_at_frame"]["value"] - 93) < 1.5
    assert query["projected_arc_latest_prior"]["frame"] == 42
    assert state({"receipt": receipt})["products"][0]["projected_arc_at_frame"] is None
    print("PASS synthetic timeline", len(errors), np.mean(errors), np.max(errors))


if __name__ == "__main__":
    vf.ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=vf.ROOT) as tmp:
        check(Path(tmp))
