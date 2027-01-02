"""Local video analysis for traceable per-item observations. No CAD writes."""

import hashlib
import json
import re
import uuid
from collections import defaultdict
from datetime import UTC, datetime
from functools import lru_cache, partial
from pathlib import Path
from time import monotonic

import cv2 as cv
import numpy as np

import video_detail
import video_frames as vf
import video_metric
import video_states
from video_guidance import CaptureGuide
from video_history import lineage, needs_review, receipt
from video_scene import Tracker, associate, consolidate, detect, handoff, refine, select
from video_source import Clip, Source, media_file, read, save, small, write_json


def live_guide(image, lang="vi"):
    return CaptureGuide().guide(image, lang)


def live_hint(image, lang="vi"):
    return live_guide(image, lang)[0]


def _scan(source, options, callback):
    tracker = Tracker()
    frames = []
    for i, t, image in source.frames(True):
        callback(0.43 * i / max(1, i, source.total), "Theo dõi vật và chuẩn")
        objects, hints = detect(image, options)
        tracker.add(i, t, objects, hints)
        frames.append(
            dict(
                frame=i,
                time_s=t,
                size=list(image.shape[1::-1]),
                candidates=len(objects),
                **hints,
            )
        )
    segments, discarded = consolidate(tracker.result(len(frames)))
    associate(segments, frames)
    segments = handoff(segments, frames)
    return {
        "frames": frames,
        "discarded": discarded,
        "segments": segments,
        "metadata": source.meta,
    }


def _read(p):
    return json.loads(p.read_text("utf-8-sig"))


def _revise(options):
    if "revision" not in options:
        return dict(options), None, None
    edits = _read(media_file(options["revision"]))
    report = media_file(edits["report"])
    if report.name != "evidence.json" or vf.sha(report) != edits["sha256"]:
        raise ValueError("Changed or unknown revision source")
    _, parent = receipt(edits)
    if parent.get("schema") != "argoptes.video/1":
        raise ValueError("Expected a video receipt")
    scanfile = media_file(report.parent / "tracks.json")
    if vf.sha(scanfile) != parent["tracks_sha256"]:
        raise ValueError("Tracking evidence changed")
    scan = _read(scanfile)
    old = {s["id"]: s for s in scan["segments"]}
    segments = []
    changed = set()
    for seg in old.values():
        if not re.fullmatch(r"Product_[0-9]{3,6}", seg["product"]) or not re.fullmatch(
            r"A[0-9s]{4,80}", seg["id"]
        ):
            raise ValueError("Invalid track metadata")
    for key, e in edits.get("changes", {}).items():
        if key not in old:
            raise ValueError("Unknown appearance")
        s = old[key]
        pid = e["product"]
        if not re.fullmatch(r"Product_[0-9]{3,6}", pid):
            raise ValueError("Use Product_001 style IDs")
        if pid != s["product"] or e.get("exclude") or e.get("split") is not None:
            changed.update((s["product"], pid))
        s["product"] = pid
        if e.get("same_item_verified") is True and "split" not in e:
            s["identity"] = "reviewed"
        if e.get("exclude") is True:
            s["exclude"] = True
        split = e.get("split")
        if split is not None:
            if type(split) != int or not s["first"] < split <= s["last"]:
                raise ValueError("Split outside segment")
            left = [r for r in s["rows"] if r["frame"] < split]
            right = [r for r in s["rows"] if r["frame"] >= split]
            if not left or not right:
                raise ValueError("Missing evidence on one side of split")
            newpid = e.get(
                "new_product", f"Product_{len(old) + len(segments) + 100:03}"
            )
            if not re.fullmatch(r"Product_[0-9]{3,6}", newpid) or newpid == pid:
                raise ValueError("Supply a distinct product for split")
            changed.add(newpid)
            joins = s.get("joins", [])
            segments.append(
                dict(
                    s,
                    joins=[[max(a, split), b] for a, b in joins if b >= split],
                    id=key + "s" + str(split),
                    first=split,
                    rows=right,
                    product=newpid,
                )
            )
            s.update(
                last=split - 1,
                rows=left,
                joins=[[a, min(b, split - 1)] for a, b in joins if a < split],
            )
    scan["segments"] = sorted([*old.values(), *segments], key=lambda s: s["first"])
    o = dict(parent["input"])
    if "details" in edits:
        o["details"] = edits["details"]
    # A link asserts identity of the original membership, never a newly
    # split, relabelled or joined item.
    withdrawn = sorted(changed.intersection(o.get("links", {})))
    for key in withdrawn:
        del o["links"][key]
    if edits.get("invalidate_scale"):
        o.update(
            verified_plane=False, print_verified=False, rulers={}, verified_static=False
        )
    return (
        o,
        {
            "report": str(report),
            "sha256": edits["sha256"],
            "version": parent["version"],
            "changes": edits.get("changes", {}),
            "withdrawn_links": withdrawn,
            "affected_products": sorted(changed),
            "affected_observations": [
                {
                    "product": p["id"],
                    "appearance": a["id"],
                    "frame": m["frame"],
                    "feature": m["feature"],
                    "unit": m["unit"],
                    "value": m["value"],
                }
                for p in parent["products"]
                if edits.get("invalidate_scale") or p["id"] in changed
                for a in p["appearances"]
                for m in a["conditional_observations"]
            ],
            "invalidate_scale": bool(edits.get("invalidate_scale")),
        },
        scan,
    )


def _keyframes(s, options):
    rows = s["rows"]
    n = int(options.get("views_per_appearance", 8))
    if not 1 <= n <= 30:
        raise ValueError("Expected 1..30 detail views per appearance")
    chosen = {r["frame"] for r in select(rows, n)}
    required = set(options.get("include_frames", []))
    chosen.update(r["frame"] for r in rows if r["frame"] in required)
    for key in ("tracks", "rulers", "features"):
        chosen.update(
            int(i) for i in options.get(key, {}) if s["first"] <= int(i) <= s["last"]
        )
    if len(chosen) > 40:
        raise ValueError("More than 40 requested detailed observations per appearance")
    return chosen


def _extract(source, scan, out, options, callback):
    segments = [s for s in scan["segments"] if not s.get("exclude")]
    detail_frames = video_detail.requested(options, scan)
    by_frame = defaultdict(list)
    opens = defaultdict(list)
    tmp = out / "Views"
    tmp.mkdir()
    for s in segments:
        best = _keyframes(s, options)
        for key in ("Measurements", "Clips", "Motion", "Geometry"):
            (out / s["product"] / key).mkdir(exist_ok=True, parents=True)
        for row in s["rows"]:
            i = row["frame"]
            if i in best:
                by_frame[i].append(s)
        opens[s["first"]].append(s)
        s["sources"] = []

    active = {}
    try:
        for i, t, img in source.frames():
            callback(0.43 + 0.30 * i / len(scan["frames"]), "Cắt đoạn và lưu ảnh gốc")
            if t != scan["frames"][i]["time_s"]:
                raise ValueError("Clock changed during decode")
            preview = small(img)
            if not source.photos:
                for s in opens[i]:
                    name = f"{s['product']}/Clips/{s['id']}.mp4"
                    s["clip"] = name
                    active[s["id"]] = s, Clip(out / name, source.fps)
                for sid, (s, clip) in list(active.items()):
                    clip.add(preview, t)
                    if i == s["last"]:
                        active.pop(sid)
                        clip.close()
            if source.photos and i not in by_frame:
                save(tmp / f"unresolved-{i:08}.jpg", preview)
            if i in by_frame or i in detail_frames:
                name = f"Views/{i:08}.png"
                save(out / name, img)
                for s in by_frame[i]:
                    s["sources"].append({"frame": i, "path": name})
    finally:
        for _, clip in active.values():
            clip.close()


def _motion(s, rows, out, o, callback):
    from video_motion import analyze_motion

    windows = []
    arcs = []
    continuous = []
    limit = min(
        0.2,
        float(o.get("motion", {}).get("limit_mm", 0.2)),
        float(o.get("limit_mm", 0.2)),
    )
    long_run = []
    run = []
    manual = any(key in o.get("motion", {}) for key in ("base_roi", "moving_roi"))

    def finish_arc():
        if len(long_run) >= 33:
            result = analyze_motion(
                long_run, {"continuous_only": True, "limit_mm": limit}
            )
            destination = continuous
            if (
                not result["constraints"]
                and len(long_run) >= 48
                and "H" not in long_run[0]
            ):
                result = analyze_motion(long_run, {"projected_arc_only": True})
                destination = arcs
            if result["constraints"]:
                result.update(
                    first=long_run[0]["frame"],
                    last=long_run[-1]["frame"],
                    image_size=list(long_run[0]["image"].shape[1::-1]),
                )
                destination.append(result)
        long_run.clear()

    def track_arc(row):
        # More angular coverage than the short in-plane windows. Keep a bounded
        # monochrome buffer. Never back-fill an occlusion or override ROI anchors.
        if (
            manual
            or row.get("clipped")
            or row.get("hand_near")
            or s.get("identity") == "tag_collision"
        ):
            finish_arc()
            return
        if long_run and (
            len(long_run) >= 160
            or row["time_s"] - long_run[-1]["time_s"] > 0.35
            or (row.get("H") is not None) != ("H" in long_run[-1])
        ):
            finish_arc()
        color = row["image"]
        preview = small(color, 640)
        ratio = np.array(preview.shape[1::-1]) / color.shape[1::-1]
        region = {}
        if row.get("H") is not None:
            # Preview pixel centres, including OpenCV's half-pixel offset.
            x, y = 1 / ratio
            region["H"] = np.asarray(row["H"]) @ np.array(
                [[x, 0, (x - 1) / 2], [0, y, (y - 1) / 2], [0, 0, 1]]
            )
            region["hull_px"] = (np.asarray(row["hull_px"]) + 0.5) * ratio - 0.5
        if row.get("polygon") is not None and len(row["polygon"]) >= 3:
            region["polygon"] = np.rint(np.asarray(row["polygon"]) * ratio)
        else:
            region["bbox"] = np.rint(np.array(row["bbox"]) * np.tile(ratio, 2))
        long_run.append(
            dict(
                frame=row["frame"],
                time_s=row["time_s"],
                image=cv.cvtColor(preview, cv.COLOR_BGR2GRAY),
                **region,
            )
        )

    if "clip" not in s:
        return {
            "status": "still",
            "projected_arcs": [],
            "states": [],
            "constraints": [],
            "windows": [],
            "warnings": [],
        }

    def process():
        if not run:
            return
        opts = o.get("motion", {})
        # Manually located anchors refer only to the first acquired position.
        if (windows or run[0]["frame"] != s["first"]) and manual:
            opts = {}
        opts = dict(
            opts,
            limit_mm=min(
                0.2, float(opts.get("limit_mm", 0.2)), float(o.get("limit_mm", 0.2))
            ),
        )
        result = analyze_motion(run, opts)
        result.update(first=run[0]["frame"], last=run[-1]["frame"])
        windows.append(result)
        run.clear()

    src = Source({"path": str(out / s["clip"])})
    for local, _, image in src.frames():
        callback()
        i = s["first"] + local
        if (
            i not in rows
            or rows[i].get("hand_near")
            or rows[i].get("clipped")
            or any(a <= i <= b for a, b in s.get("joins", []))
        ):
            finish_arc()
            process()
            continue
        row = dict(rows[i], image=image)
        if run and (row["time_s"] - run[-1]["time_s"] > 0.35 or len(run) >= 32):
            process()
        if (
            o.get("verified_plane") is True
            and o.get("print_verified") is True
            and o.get("board") not in ("none", False)
            and not s.get("joins")
            and s.get("identity") != "tag_collision"
        ):
            check = video_metric.board(image, dict(o, moving=True))
            if (
                check
                and check["valid"]
                and not check.get("distortion")
                and not check.get("warp")
            ):
                row["H"] = check["H"]
                row["hull_px"] = check["hull_px"]
        if run and (row.get("H") is None) != (run[-1].get("H") is None):
            process()
        track_arc(row)
        run.append(row)
    process()
    finish_arc()
    if src.meta["decoded"] != s["last"] - s["first"] + 1:
        raise ValueError("Cut frame count mismatch")
    # A long fit has one origin. Do not report the same motion again as
    # several unrelated offsets. Preserve competing fits for diagnosis.
    superseded = []
    if continuous or arcs:
        active = []
        for w in windows:
            covered = any(
                w["first"] <= x["last"] and x["first"] <= w["last"]
                for x in continuous + arcs
            )
            (superseded if covered else active).append(w)
        windows = sorted(active + continuous, key=lambda w: w["first"])
    return {
        "status": "candidate"
        if arcs or any(w["constraints"] for w in windows)
        else "insufficient",
        "windows": windows,
        "superseded_windows": superseded,
        "projected_arcs": arcs,
        "states": [
            r
            for w in sorted(windows + arcs, key=lambda x: x["first"])
            for r in w["states"]
        ],
        "constraints": [
            dict(r, first=w["first"], last=w["last"])
            for w in windows + arcs
            for r in w["constraints"]
        ],
        "warnings": list(
            dict.fromkeys(r for w in windows + arcs for r in w["warnings"])
        ),
        "clip": s["clip"],
        "origin_frame": s["first"],
        "limits": "Observed intervals only. Each window has a new baseline. Do not infer stops or bridge gaps.",
    }


_VIEW_BUDGET = 96 * 1024 * 1024


def _process(s, scan, out, o, callback):
    from video_review import overlay

    rows = {r["frame"]: r for r in s["rows"]}
    frames = scan["frames"]
    views = []
    # A single appearance can have dozens of 4K keyframes. Keep at most two
    # paged frames resident during feature tracking, never downsample to fit.
    cached = lru_cache(maxsize=2)(read)
    resident = 0
    for v in s["sources"]:
        callback()
        i = v["frame"]
        if i not in rows:
            continue
        im = read(out / v["path"])
        sample = refine(im, rows[i], frames[i]["size"])
        sample.update(
            path=v["path"],
            calibration=video_metric.board(im, o)
            if o.get("board") not in (False, "none")
            else None,
        )
        if resident + im.nbytes > _VIEW_BUDGET:
            sample["image"] = partial(cached, out / v["path"])
        else:
            resident += im.nbytes
        views.append(sample)
        del im
    metrics = video_metric.measure(views, o)
    from video_axes import axes
    from video_rings import rings

    for view in views:
        callback()
        active = dict(view, image=video_metric._pixels(view))
        view["axes"] = axes(active)
        if o.get("rings", True):
            metrics["measurements"].extend(rings(active))
        del active
        view["auto_ruler"] = next(
            (a for a in metrics.get("auto_ruler", []) if a["frame"] == view["frame"]),
            None,
        )
    if needs_review(s):
        metrics["warnings"].append("IDENTITY_REVIEW")
        for r in metrics["measurements"]:
            r["conditional"] = False
            if r["scope"] == "verified_plane":
                r["scope"] = "board_projection"
            elif r["scope"] == "verified_static":
                r["scope"] = "spatial_estimate"
            elif r["scope"] == "ruler_axis":
                r["scope"] = "ruler_estimate"
        metrics["conditional_observations"] = []
    summaries = []
    for sample in views:
        i = sample["frame"]
        calibration = sample["calibration"]
        rows_for_frame = [r for r in metrics["measurements"] if r["frame"] == i]
        name = f"{s['product']}/Measurements/{s['id']}-{i:08}.jpg"
        sample["identity_review"] = needs_review(s)
        overlay(
            dict(sample, image=video_metric._pixels(sample)), rows_for_frame, out / name
        )
        del sample["image"]
        for row in rows_for_frame:
            row.update(
                overlay=name,
                calibration_source=row.get("source"),
                source=sample["path"],
                appearance=s["id"],
                product=s["product"],
            )
        summaries.append(
            {
                "frame": i,
                "time_s": sample["time_s"],
                "original": sample["path"],
                "overlay": name,
                "hand": sample["hand_near"],
                "clipped": sample["clipped"],
                "axes": sample["axes"]["angles"],
                "native_refined": sample["native_refined"],
                "ticks": (sample.get("auto_ruler") or {}).get("count"),
                "board": bool(calibration and calibration["valid"]),
                "check_mm": calibration["holdout_mm"] if calibration else None,
            }
        )
    cached.cache_clear()
    metrics["samples"] = views
    geometry = f"{s['product']}/Geometry/{s['id']}.json"
    write_json(out / geometry, metrics)
    del views
    motion = _motion(s, rows, out, o, callback)
    path = f"{s['product']}/Motion/{s['id']}.json"
    write_json(out / path, motion)
    end = s["last"] + 1
    return {
        "id": s["id"],
        "first": s["first"],
        "last": s["last"],
        "start_s": frames[s["first"]]["time_s"],
        "end_s": frames[end]["time_s"]
        if end < len(frames)
        else scan["metadata"].get("duration_s"),
        "detected_frames": len(s["rows"]),
        "possible_same": s["possible_same"],
        "boundary": s.get("boundary"),
        "identity": s.get("identity", "provisional"),
        "joins": s.get("joins", []),
        "clip": s.get("clip"),
        "geometry": geometry,
        "motion": path,
        "motion_status": motion["status"],
        "constraints": motion["constraints"],
        "views": summaries,
        "warnings": metrics["warnings"],
        "conditional_observations": metrics["conditional_observations"],
    }


def analyze(options, progress=None, cancel=None):
    """Analyze local media and publish a new immutable evidence directory."""
    start = monotonic()
    last = -1

    def callback(frac, msg):
        nonlocal last
        if cancel is not None and cancel.is_set():
            raise InterruptedError("Analysis cancelled")
        if progress and (frac - last > 0.003 or frac >= 1):
            progress(frac, msg)
            last = frac

    callback(0, "Kiểm tra nguồn")
    o, parent, scan = _revise(options)
    source = Source(o)
    base = Path(o.get("output", vf.ROOT)).resolve()
    if not base.is_relative_to(vf.ROOT.parent.resolve()):
        raise ValueError("Output outside media root")
    out = base / ("Twin-" + uuid.uuid4().hex)
    out.mkdir(parents=True)
    if any(type(i) != int or i < 0 for i in o.get("include_frames", [])):
        raise ValueError("include_frames requires zero-based frame numbers")
    if "identity_tags" in o:
        cols, rows = o.get("charuco", {}).get("size", (7, 10))
        if not all(
            type(t) == int and cols * rows // 2 <= t < 50 for t in o["identity_tags"]
        ):
            raise ValueError("Use distinct DICT_4X4_50 IDs outside C01")
    if scan is None:
        scan = _scan(source, o, callback)
    elif scan["metadata"]["sources"] != source.hashes:
        raise ValueError("Original evidence changed")
    for seg in scan["segments"]:
        for r in seg["rows"]:
            if not 0 <= r["frame"] < len(scan["frames"]):
                raise ValueError("Bad track frame")
    write_json(out / "tracks.json", scan)
    _extract(source, scan, out, o, callback)
    groups = defaultdict(list)
    segments = [s for s in scan["segments"] if not s.get("exclude")]
    for index, s in enumerate(segments):
        callback(
            0.73 + 0.23 * index / len(segments), "Đo hình học và kiểm tra chuyển động"
        )
        if any(a["last"] >= s["first"] for a in groups[s["product"]]):
            raise ValueError("Same product cannot have overlapping appearances")
        groups[s["product"]].append(
            _process(s, scan, out, o, lambda: callback(last, ""))
        )
    details = video_detail.inspect_details(o, scan, out, lambda: callback(last, ""))
    version = 1 if not parent else parent["version"] + 1
    now = datetime.now(UTC).isoformat()
    capture = hashlib.sha256(
        json.dumps(list(source.hashes.values())).encode()
    ).hexdigest()
    stamp = o.get("captured_at")
    if stamp is not None:
        stamp = datetime.fromisoformat(stamp)
        if stamp.tzinfo is None:
            raise ValueError("Require UTC offset for capture time")
        stamp = stamp.astimezone(UTC).isoformat()
    products = []
    for key, ap in groups.items():
        path = key + "/DigitalTwin.json"
        item = {
            "id": key,
            "appearances": ap,
            "digital_twin": path,
            "envelope_model": video_states.aggregate(ap),
        }
        products.append(item)
        link = o.get("links", {}).get(key)
        if link and any(needs_review(x) for x in ap):
            raise ValueError("Resolve uncertain identity before linking captures")
        history = lineage(link, key)
        if any(h["capture"] == capture for h in history):
            raise ValueError("Duplicate capture in item history. Use revision instead")
        order = (
            "unverified"
            if not history or not stamp or not history[-1]["at"]
            else ("newer" if stamp > history[-1]["at"] else "historical")
        )
        write_json(
            out / path,
            dict(
                **item,
                history=history,
                details=[t for t in details if t["product"] == key],
                sequence=len(history) + 1,
                capture=capture,
                captured_at=stamp,
                processed_at=now,
                chronology=order,
                schema="argoptes.product/1",
                version=version,
                previous=parent,
                sources=source.hashes,
                cad_write=False,
                current_state=None,
                observed_through_frame=ap[-1]["last"],
                unknown=[
                    "material",
                    "manufacturing_tolerances",
                    "mechanical_stops",
                    "force",
                ],
                conditional_observations=[
                    r for a in ap for r in a["conditional_observations"]
                ],
            ),
        )
    source.verify()
    report = out / "evidence.json"
    result = {
        "schema": "argoptes.video/1",
        "version": version,
        "input": o,
        "previous": parent,
        "tracks_sha256": vf.sha(out / "tracks.json"),
        "metadata": source.meta,
        "products": products,
        "details": details,
        "frames": len(scan["frames"]),
        "detected": sum(bool(f["candidates"]) for f in scan["frames"]),
        "unresolved_views": [
            {"frame": i, "thumbnail": f"Views/unresolved-{i:08}.jpg"}
            for i in range(len(scan["frames"]))
            if source.photos and (out / f"Views/unresolved-{i:08}.jpg").exists()
        ],
        "incomplete_frames": [
            f["frame"] for f in scan["frames"] if not f["candidates"]
        ],
        "cad_write": False,
        "independent_physical_validation": False,
        "warnings": ["NO_OBJECT_EVIDENCE"] if not products else [],
        "processing_s": round(monotonic() - start, 3),
    }
    callback(0.97, "Lập báo cáo kiểm tra")
    from video_review import review

    write_json(report, result)
    review(out, result)
    hashes = {
        p.relative_to(out).as_posix(): vf.sha(p) for p in out.rglob("*") if p.is_file()
    }
    write_json(out / "manifest.json", hashes)
    callback(1, "Hoàn tất")
    return {
        "action": "video_twin",
        "manifest_sha256": vf.sha(out / "manifest.json"),
        "report": str(report),
        "review": str(out / "Review.html"),
        "sheet": str(out / "survey.jpg"),
        "sha256": hashes["evidence.json"],
        "version": version,
        "products": products,
        "details": details,
        "frames": result["frames"],
        "detected": result["detected"],
        "warnings": result["warnings"],
        "cad_write": False,
    }
