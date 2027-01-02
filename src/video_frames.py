"""Time-stratified video observations. No shared object pose or metric scale implied."""

from pathlib import Path
import hashlib
import os
import json
import uuid

import cv2 as cv
import numpy as np


ROOT = Path(os.environ.get("ARGOPTES_MEDIA") or Path.home() / "Videos") / "Argoptes"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def extract(options):
    path = Path(options["path"]).resolve(strict=True)
    if not path.is_relative_to(ROOT.parent.resolve()) or not path.is_file():
        raise ValueError("Video input must be a file under " + str(ROOT.parent))
    limit = int(options.get("limit", 12))
    hz = float(options.get("hz", 4))
    roi = options.get("roi", [0, 0, 1, 1])
    x, y, X, Y = roi
    if not (0 <= x < X <= 1 and 0 <= y < Y <= 1 and 1 <= limit <= 40 and 0 < hz <= 30):
        raise ValueError("Expected normalized ROI, limit 1..40, hz in (0,30]")
    settings = [
        str(path),
        sha(path),
        limit,
        hz,
        roi,
        cv.__version__,
        sha(Path(__file__)) if Path(__file__).is_file() else "video-v1",
    ]
    key = hashlib.sha256(json.dumps(settings).encode()).hexdigest()
    index = ROOT / (key + ".json")
    if index.exists():
        cached = json.loads(index.read_text())
        if all(
            Path(p).is_file() and sha(Path(p)) == h for p, h in cached["files"].items()
        ):
            return dict(cached["summary"], cached=True)
    out = ROOT / uuid.uuid4().hex
    out.mkdir(parents=True)
    detector = cv.aruco.ArucoDetector(
        cv.aruco.getPredefinedDictionary(cv.aruco.DICT_4X4_50)
    )
    rows, thumbs, tiles = [], [], []
    cap = cv.VideoCapture(str(path), cv.CAP_FFMPEG)
    count = sampled = 0
    try:
        total = int(cap.get(cv.CAP_PROP_FRAME_COUNT))
        fps = cap.get(cv.CAP_PROP_FPS)
        if not cap.isOpened() or total < 1 or not 0 < fps < 1000:
            raise ValueError("Unreadable video or missing frame count / FPS")
        step = max(1, round(fps / hz))
        for slot in range(min(total, limit)):
            end = (slot + 1) * total // min(total, limit)
            best = None
            start = count
            while count < end:
                i = count
                if not cap.grab():
                    break
                count += 1
                if (i - start) % step:
                    continue
                ok, frame = cap.retrieve()
                if not ok:
                    continue
                sampled += 1
                h, w = frame.shape[:2]
                crop = frame[int(y * h) : int(Y * h), int(x * w) : int(X * w)]
                if not crop.size:
                    raise ValueError("ROI empty at decoded resolution")
                gray = cv.cvtColor(crop, cv.COLOR_BGR2GRAY)
                scale = min(1, 640 / max(gray.shape))
                small = cv.resize(
                    gray, None, fx=scale, fy=scale, interpolation=cv.INTER_AREA
                )
                thumb = cv.resize(small, (64, 64), interpolation=cv.INTER_AREA)
                score = cv.Laplacian(small, cv.CV_32F).var().item()
                if best is None or score > best[0]:
                    best = score, i, thumb, frame
            if best is None:
                continue
            score, i, thumb, frame = best
            if any(cv.absdiff(t, thumb).mean() < 3 for t in thumbs):
                continue
            thumbs.append(thumb)
            file = out / f"frame_{i:08}.png"
            if not cv.imwrite(str(file), frame, [cv.IMWRITE_PNG_COMPRESSION, 1]):
                raise IOError(str(file))
            corners, ids, _ = detector.detectMarkers(frame)
            markers = (
                []
                if ids is None
                else [
                    dict(id=int(j), xy=p[0].tolist()) for j, p in zip(ids.flat, corners)
                ]
            )
            rows.append(
                dict(
                    path=str(file),
                    frame=i,
                    approx_s=i / fps,
                    sharpness=score,
                    markers=markers,
                )
            )
            tile = np.zeros((200, 320, 3), np.uint8)
            s = min(320 / w, 176 / h)
            pic = cv.resize(frame, None, fx=s, fy=s, interpolation=cv.INTER_AREA)
            tile[: pic.shape[0], : pic.shape[1]] = pic
            cv.putText(
                tile, f"#{i}   tags {len(markers)}", (5, 193), 0, 0.5, (255, 255, 255)
            )
            tiles.append(tile)
    finally:
        cap.release()
    if not rows:
        raise ValueError("No frames decoded")
    sheet = out / "survey.jpg"
    while len(tiles) % 3:
        tiles.append(np.zeros_like(tiles[0]))
    if not cv.imwrite(
        str(sheet),
        np.vstack([np.hstack(tiles[i : i + 3]) for i in range(0, len(tiles), 3)]),
    ):
        raise IOError(str(sheet))
    report = out / "evidence.json"
    summary = dict(
        action="video",
        report=str(report),
        sheet=str(sheet),
        decoded=count,
        sampled=sampled,
        selected=len(rows),
        tagged=sum(bool(r["markers"]) for r in rows),
        incomplete=count != total,
        scale=None,
        scope="Per-frame only. Verify object motion, plane and reference separately.",
    )
    result = dict(summary, views=rows, sha256={str(path): settings[1]}, fps=fps)
    report.write_text(json.dumps(dict(input=options, result=result), indent=2), "utf8")
    files = {str(f): sha(f) for f in out.iterdir()}
    tmp = out / "index.tmp"
    tmp.write_text(json.dumps(dict(files=files, summary=summary)))
    tmp.replace(index)
    return dict(summary, cached=False)
