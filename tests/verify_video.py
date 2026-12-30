"""Smoke test with independently moving foreground and marker."""

import json
import sys
import tempfile
from pathlib import Path
import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import video_frames as vf
from eyes11 import run

vf.ROOT.mkdir(exist_ok=True, parents=True)
with tempfile.TemporaryDirectory(dir=vf.ROOT) as folder:
    vf.ROOT = Path(folder) / "reports"
    clip = Path(folder) / "test.avi"
    writer = cv.VideoWriter(str(clip), cv.VideoWriter_fourcc(*"MJPG"), 10, (640, 360))
    assert writer.isOpened()
    marker = cv.aruco.generateImageMarker(
        cv.aruco.getPredefinedDictionary(cv.aruco.DICT_4X4_50), 3, 100
    )
    for obj, tag in [(160, 20), (160, 20), (300, 20), (300, 500), (200, None)]:
        frame = np.full((360, 640, 3), 255, np.uint8)
        if tag is not None:
            frame[20:120, tag : tag + 100] = marker[:, :, None]
        cv.rectangle(frame, (obj, 150), (obj + 100, 300), (20, 50, 10), -1)
        for i in range(10):
            writer.write(cv.GaussianBlur(frame, (25, 25), 6) if i == 0 else frame)
    writer.release()
    opts = dict(path=str(clip), limit=5, hz=5)
    r = run("video", opts)
    print(r)
    assert r["selected"] == 4 and r["tagged"] == 3 and r["scale"] is None
    rows = json.loads(Path(r["report"]).read_text())["result"]["views"]
    assert all(row["frame"] % 10 for row in rows)
    assert run("video", opts)["cached"]
    Path(rows[0]["path"]).write_bytes(b"invalid")
    assert not run("video", opts)["cached"]
    assert run("video", dict(opts, roi=[0, 0.4, 1, 1]))["selected"] == 3
    print("PASS")
