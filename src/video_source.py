"""Bounded, presentation-order decoding and accurate frame cuts for local sources."""

import csv
import json
import math
from fractions import Fraction
from pathlib import Path
from time import monotonic

import av
import cv2 as cv
import numpy as np

import video_frames as vf
from vision4 import read


def media_file(value):
    p = Path(value).resolve(strict=True)
    if not p.is_file() or not p.is_relative_to(vf.ROOT.parent.resolve()):
        raise ValueError("Expected a local file under " + str(vf.ROOT.parent))
    return p


def write_json(path, data):
    def native(x):
        if isinstance(x, np.ndarray):
            return x.tolist()
        if isinstance(x, np.generic):
            return x.item()
        raise TypeError(type(x).__name__)

    path.write_text(
        json.dumps(data, ensure_ascii=False, allow_nan=False, default=native, indent=2),
        encoding="utf8",
    )


def save(path, image):
    ok, b = cv.imencode(
        path.suffix, image, [cv.IMWRITE_PNG_COMPRESSION, 1, cv.IMWRITE_JPEG_QUALITY, 94]
    )
    if not ok:
        raise OSError("Image encode failed")
    path.write_bytes(b.tobytes())


def small(image, edge=960):
    h, w = image.shape[:2]
    if max(h, w) <= edge:
        return image
    k = edge / max(h, w)
    return cv.resize(image, (round(w * k), round(h * k)), interpolation=cv.INTER_AREA)


def receiver_times(file):
    with file.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != ["frame", "elapsed_ns"]:
            raise ValueError("Unrecognized timestamp CSV")
        times = []
        for i, row in enumerate(reader):
            t = int(row["elapsed_ns"]) / 1e9
            if int(row["frame"]) != i or (i == 0 and t != 0) or (i and t <= times[-1]):
                raise ValueError("Invalid webcam timestamp sequence")
            times.append(t)
    if not times:
        raise ValueError("Empty webcam timestamp sidecar")
    return times


class Source:
    def __init__(self, options):
        self.photos = "photos" in options
        if self.photos == ("path" in options):
            raise ValueError("Provide either path or photos")
        files = options.get("photos") if self.photos else [options["path"]]
        if not isinstance(files, list) or not 1 <= len(files) <= 512:
            raise ValueError("Expected 1..512 source files")
        self.files = [media_file(p) for p in files]
        self.hashes = {str(p): vf.sha(p) for p in self.files}
        self.timestamps = None
        self.total = len(files)
        self.fps = 0
        self.meta = {
            "kind": "photos" if self.photos else "video",
            "sources": self.hashes,
        }
        self.start = monotonic()
        if self.photos:
            return
        p = self.files[0]
        sidecar = Path(str(p) + ".timestamps.csv")
        if sidecar.exists():
            sidecar = media_file(sidecar)
            self.timestamps = receiver_times(sidecar)
            self.hashes[str(sidecar)] = vf.sha(sidecar)
        with av.open(str(p), options={"protocol_whitelist": "file"}) as container:
            if not container.streams.video:
                raise ValueError("Missing video stream")
            st = container.streams.video[0]
            self.fps = float(st.average_rate or st.guessed_rate or 0)
            self.total = st.frames or round(
                (container.duration or 0) * self.fps / av.time_base
            )
            self.meta.update(
                fps=self.fps,
                codec=st.codec_context.name,
                time_base=str(st.time_base),
                clock="host_receive" if self.timestamps else "presentation",
                expected_frames=st.frames,
                encoded_size=[st.width, st.height],
            )

    def verify(self):
        if any(vf.sha(Path(path)) != digest for path, digest in self.hashes.items()):
            raise ValueError("Source changed during analysis")

    def frames(self, preview=False):
        if self.photos:
            for i, file in enumerate(self.files):
                im = read(file)
                yield i, None, small(im) if preview else im
            return
        with av.open(
            str(self.files[0]), options={"protocol_whitelist": "file"}
        ) as container:
            st = container.streams.video[0]
            st.thread_type = "AUTO"
            st.thread_count = 4
            first, last, shape = None, -1, None
            n = 0
            for i, frame in enumerate(container.decode(st)):
                if self.timestamps is not None:
                    if i >= len(self.timestamps):
                        raise ValueError("Missing webcam timestamps")
                    t = self.timestamps[i]
                elif frame.pts is not None:
                    pts = frame.pts * frame.time_base
                    if first is None:
                        first = pts
                        self.meta["pts_origin"] = int(frame.pts)
                    t = float(pts - first)
                else:
                    raise ValueError("No frame timestamps. Remux with reliable timing.")
                if t <= last or not math.isfinite(t):
                    raise ValueError("Non-monotonic presentation time")
                last = t
                rot = int(frame.rotation) % 360
                if rot not in (0, 90, 180, 270):
                    raise ValueError("Unsupported display rotation")
                if shape is None:
                    shape = (frame.width, frame.height, rot)
                    self.meta.update(
                        rotation=rot,
                        transfer=frame.color_trc,
                        hdr_base_only=frame.color_trc in (16, 18),
                    )
                if shape != (frame.width, frame.height, rot):
                    raise ValueError("Resolution or orientation changed mid-stream")
                k = min(1, 960 / max(frame.width, frame.height)) if preview else 1
                # Preserve the native spatial grid for metrology. Use only the SDR/HLG
                # base layer for tracking. No photometric inference from this conversion.
                img = frame.reformat(
                    width=round(frame.width * k),
                    height=round(frame.height * k),
                    format="bgr24",
                ).to_ndarray()
                if rot:
                    img = np.ascontiguousarray(np.rot90(img, rot // 90))
                n += 1
                yield i, t, img
            if not n or (self.timestamps is not None and n != len(self.timestamps)):
                raise ValueError("Empty video or timestamp length mismatch")
            if st.frames and st.frames != n:
                raise ValueError(f"Decoded {n} frames, container declares {st.frames}")
            self.meta["decoded"] = n
            self.meta["duration_s"] = last + (
                float(frame.duration * frame.time_base)
                if frame.duration
                else 1 / (self.fps or 25)
            )


class Clip:
    """Silent, review-size H.264 excerpt with original relative presentation times."""

    def __init__(self, path, fps):
        self.file = av.open(
            str(path), "w", format="mp4", options={"movflags": "+faststart"}
        )
        self.stream = self.file.add_stream(
            "libx264", rate=Fraction(fps or 25).limit_denominator(10000)
        )
        self.stream.pix_fmt = "yuv420p"
        self.stream.options = {"preset": "veryfast", "crf": "17", "bf": "0"}
        self.base = Fraction(1, 90000)
        self.stream.codec_context.time_base = self.base
        self.first = None
        self.count = 0

    def add(self, image, t):
        if self.first is None:
            self.first = t
            h, w = image.shape[:2]
            self.stream.width, self.stream.height = w - w % 2, h - h % 2
        vf = av.VideoFrame.from_ndarray(image, format="bgr24")
        vf.pts = round((t - self.first) / self.base)
        vf.time_base = self.base
        for packet in self.stream.encode(vf):
            self.file.mux(packet)
        self.count += 1

    def close(self):
        try:
            for packet in self.stream.encode():
                self.file.mux(packet)
        finally:
            self.file.close()
