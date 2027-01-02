"""Replay known 2D angles, source clock, obstructions and hard cuts."""

import sys
import tempfile
from pathlib import Path

import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import video_detail
import video_follow
import video_frames
from video_source import Clip


def scene(turn):
    out = np.full((360, 640, 3), 190, np.uint8)
    for angle in [0, turn]:
        d = np.deg2rad(angle)
        pts = np.rint(
            [430, 230] - np.linspace(0, 210, 211)[:, None] * [np.cos(d), np.sin(d)]
        ).astype("int32")
        cv.line(out, pts[0], pts[-1], (52, 52, 52), 5, cv.LINE_AA)
        for pt in pts[7::12]:
            cv.circle(out, pt, 2, (140, 140, 140), -1, cv.LINE_AA)
    return out


def test(out):
    clip = Clip(out / "test.mp4", 25)
    frames = []
    for i in range(13):
        im = scene(30 + (i - 6) * 0.55)
        if i == 2:
            im = 255 - im
        if i == 10:
            cv.rectangle(im, (300, 130), (325, 180), (220, 220, 220), -1)
        frames.append({"frame": i, "time_s": 10 + i * 0.04})
        clip.add(im, frames[-1]["time_s"])
    clip.close()
    q = {"frame": 6, "follow_frames": 6, "roi": [0.25, 0.15, 0.8, 0.8]}
    s = {"clip": "test.mp4", "first": 0, "last": 12, "id": "A0001", "rows": frames[:]}
    axes = {
        "angles": [{"i": 0, "j": 1, "intersection_px": [430, 230]}],
        "segments": [
            {"a": [220, 230], "b": [430, 230]},
            {"a": [430 - 210 * np.cos(np.pi / 6), 125], "b": [430, 230]},
        ],
    }

    def run():
        return video_follow.follow(q, s, axes, (640, 360), frames, out, 1, lambda: None)

    r = run()
    assert (
        r["first"] == 3 and r["last"] == 9 and r["count"] == 7 and not r["conditional"]
    ), r
    assert r["stops"] == [
        {"frame": 2, "reason": "SCENE_CHANGE"},
        {"frame": 10, "reason": "LOST_LINE_SUPPORT"},
    ]
    errors = []
    for item in r["samples"]:
        i = item["frame"]
        errors.append(abs(item["angle_deg"] - (30 + (i - 6) * 0.55)))
        assert item["time_s"] == frames[i]["time_s"]
        assert np.asarray(item["lines_px"]).shape == (2, 2, 2)
        assert (out / item["overlay"]).stat().st_size
    assert max(errors) < 0.25
    s["rows"] = [f for f in frames if f["frame"] not in (4, 8)]
    short = run()
    assert [i["frame"] for i in short["samples"]] == [5, 6, 7]
    s["rows"] = frames[:]
    s["joins"] = [[5, 5], [7, 7]]
    assert run()["status"] == "abstained"
    s["joins"] = []
    frames[7]["time_s"] += 0.55
    assert run()["last"] == 6
    frames[7]["time_s"] -= 0.55
    axes["angles"][0]["outside_roi"] = True
    assert run()["stops"][0]["reason"] == "EXTRAPOLATED_PAIR"
    axes["angles"][0]["outside_roi"] = False
    axes["angles"] *= 2
    assert run()["status"] == "abstained"
    s["clip"] = None
    assert run()["status"] == "abstained"
    for bad in [True, 0, -1, 61, 2.5]:
        try:
            video_detail.requested(
                {"details": [dict(q, follow_frames=bad)]}, {"frames": frames}
            )
        except ValueError:
            continue
        raise AssertionError(bad)
    print("Projected angle max abs error (deg)", max(errors))
    print(r["stops"], [(i["frame"], round(i["angle_deg"], 3)) for i in r["samples"]])


if __name__ == "__main__":
    cv.setNumThreads(2)
    video_frames.ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=video_frames.ROOT) as folder:
        out = Path(folder)
        (out / "Details").mkdir()
        test(out)
