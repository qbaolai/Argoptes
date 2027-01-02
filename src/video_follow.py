"""Conservative, anchor-relative image angles from a silent review clip."""

import av
import cv2 as cv
import numpy as np

from video_source import save


def _strip(gray, line):
    # Recheck the *entire* measured support, including between flow features.
    u, v = line
    d = (v - u) / np.linalg.norm(v - u)
    n = np.array([-d[1], d[0]])
    xy = np.linspace(u, v, 81)[:, None] + n * np.arange(-4, 5)[:, None]
    return cv.remap(gray, xy.astype("f"), None, cv.INTER_LINEAR).astype("f")


def _track(src, dst, line):
    """Each frame must independently match the anchor, never a propagated fit."""
    p = np.linspace(*line, 25).astype("f")
    kw = {"winSize": (21, 21), "maxLevel": 2}
    x, ok, e = cv.calcOpticalFlowPyrLK(src, dst, p, None, **kw)
    y, valid, _ = cv.calcOpticalFlowPyrLK(dst, src, x, None, **kw)
    good = (
        (ok & valid).ravel().astype(bool)
        & (np.linalg.norm(y - p, axis=1) < 1.25)
        & (e.ravel() < 22)
    )
    if good.sum() < 15 or not good[:4].any() or not good[-4:].any():
        return None
    vx, vy, u, v = cv.fitLine(x[good], cv.DIST_HUBER, 0, 0.01, 0.01).ravel()
    d = np.array([vx, vy])
    residual = abs((x[good] - [u, v]) @ [-vy, vx])
    if np.percentile(residual, 90) > 0.8:
        return None
    # Keep the original support length and reject appreciable drift.
    along = np.median((x[good] - p[good]) @ d)
    fit = np.array([u, v]) + np.outer((line - [u, v]) @ d + along, d)
    if (
        np.linalg.norm(fit - line, axis=1).max()
        > 0.35 * np.linalg.norm(line[1] - line[0])
        or (fit < 6).any()
        or (fit >= np.array(dst.shape[::-1]) - 6).any()
    ):
        return None
    a, b = _strip(src, line), _strip(dst, fit)
    diff = np.abs(a - b).mean(axis=1)
    if (
        diff.max() > 30
        or diff.mean() > 14
        or np.any((np.ptp(a, axis=1) > 40) & (np.ptp(b, axis=1) < 14))
    ):
        return None
    return fit


def _angle(lines):
    u, v = lines[:, 1] - lines[:, 0]
    return float(np.degrees(np.arctan2(abs(u[0] * v[1] - u[1] * v[0]), abs(u @ v))))


def _excerpt(clip, first, lo, hi, frames, callback):
    """Reconcile local ordinal and PTS with the original source clock."""
    gray = {}
    with av.open(str(clip), options={"protocol_whitelist": "file"}) as container:
        for local, frame in enumerate(container.decode(video=0)):
            callback()
            i = first + local
            if i > hi:
                break
            if i < lo:
                continue
            elapsed = frames[i]["time_s"] - frames[first]["time_s"]
            if frame.time is None or abs(elapsed - frame.time) > 0.001:
                break
            gray[i] = cv.cvtColor(frame.to_ndarray(format="bgr24"), cv.COLOR_BGR2GRAY)
    return gray


def follow(q, appearance, axes, size, frames, out, index, callback):
    """The appearance provides timing only. No inferred pivot or part identity."""
    radius, seed = q["follow_frames"], q["frame"]
    clip = appearance.get("clip") if appearance else None
    stops = []
    result = {
        "status": "abstained",
        "scope": "image_only",
        "requested_radius": radius,
        "count": 0,
        "first": None,
        "last": None,
        "samples": [],
        "stops": stops,
        "clip": clip,
        "appearance": appearance["id"] if appearance else None,
        "conditional": False,
        "origin": "operator_roi",
        "anchor": seed,
        "cad_write": False,
    }

    def reject(reason):
        stops.append({"frame": seed, "reason": reason})
        return result

    if not clip:
        return reject("NO_APPEARANCE_CLIP")
    if len(axes["angles"]) != 1:
        return reject("NEED_ONE_AXIS_PAIR")
    pair = axes["angles"][0]
    if pair.get("intersection_px") is None or pair.get("outside_roi"):
        return reject("EXTRAPOLATED_PAIR")
    edges = [axes["segments"][pair[k]] for k in ("i", "j")]
    rows = {r["frame"]: r for r in appearance["rows"]}
    first = appearance["first"]
    lo, hi = max(first, seed - radius), min(appearance["last"], seed + radius)
    path = (out / clip).resolve()
    if not path.is_relative_to(out.resolve()) or not path.is_file():
        return reject("NO_APPEARANCE_CLIP")
    try:
        images = _excerpt(path, first, lo, hi, frames, callback)
    except av.error.FFmpegError:
        return reject("UNREADABLE_CLIP")

    def blocked(i):
        if i not in images:
            return "MISSING_FRAME_OR_CLOCK"
        if i not in rows or any(a <= i <= b for a, b in appearance.get("joins", [])):
            return "DETECTION_GAP"
        if rows[i].get("clipped"):
            return "CLIPPED"
        return None

    if blocked(seed):
        return reject(blocked(seed))
    src = images[seed]
    result["preview_size"] = list(src.shape[::-1])
    scale = np.asarray(src.shape[::-1]) / size
    # Shorten both axes away from the common joint and potential fingertips.
    # These are supports, not the measured ends of a part.
    lines = []
    for edge in edges:
        line = (np.asarray([edge["a"], edge["b"]]) + 0.5) * scale - 0.5
        meet = (np.asarray(pair["intersection_px"]) + 0.5) * scale - 0.5
        if np.linalg.norm(line[0] - meet) < np.linalg.norm(line[1] - meet):
            line = line[::-1]
        line = np.linspace(*line, 21)[[1, 16]]
        if (
            np.linalg.norm(line[1] - line[0]) < 42
            or (line < 6).any()
            or (line >= np.array(src.shape[::-1]) - 6).any()
            or np.median(np.ptp(_strip(src, line), axis=1)) < 25
        ):
            return reject("WEAK_ANCHOR")
        lines.append(line)
    lines = np.asarray(lines)
    accepted = {seed: lines}
    for step, bound in ((-1, lo), (1, hi)):
        for i in range(seed + step, bound + step, step):
            callback()
            prev = i - step
            reason = blocked(i)
            if not reason:
                dt = step * (frames[i]["time_s"] - frames[prev]["time_s"])
                dst = images[i]
                if not 0 < dt <= 0.35:
                    reason = "CLOCK_GAP"
                elif (
                    dst.shape != src.shape
                    or cv.mean(cv.absdiff(images[prev], dst))[0] > 32
                ):
                    reason = "SCENE_CHANGE"
                else:
                    fits = [_track(src, dst, line) for line in lines]
                    if any(fit is None for fit in fits):
                        reason = "LOST_LINE_SUPPORT"
                    elif (
                        np.linalg.norm(np.asarray(fits) - accepted[prev], axis=2).max()
                        > 18
                    ):
                        reason = "DISCONTINUITY"
            if reason:
                stops.append({"frame": i, "reason": reason})
                break
            accepted[i] = np.asarray(fits)
    if len(accepted) < 3:
        return reject("SHORT_RUN")
    samples = []
    for i, fits in sorted(accepted.items()):
        callback()
        t = frames[i]["time_s"]
        angle = _angle(fits)
        name = f"Details/D{index:03}-follow-{i:08}.jpg"
        image = cv.cvtColor(images[i], cv.COLOR_GRAY2BGR)
        for line, color in zip(fits, [(255, 215, 40), (210, 90, 240)]):
            p, r = np.rint(line).astype("int32")
            cv.line(image, p, r, color, 2, cv.LINE_AA)
            for pt in (p, r):
                cv.circle(image, pt, 4, color, 1, cv.LINE_AA)
        caption = f"#{i}  {t:.3f}s  {angle:.2f} deg  IMAGE ONLY"
        for thickness, color in [(3, (10, 10, 10)), (1, (120, 250, 235))]:
            cv.putText(image, caption, (6, 19), 0, 0.5, color, thickness, cv.LINE_AA)
        save(out / name, image)
        samples.append(
            {
                "frame": i,
                "time_s": t,
                "angle_deg": angle,
                "lines_px": fits.tolist(),
                "overlay": name,
            }
        )
    result.update(
        status="observed",
        count=len(samples),
        first=min(accepted),
        last=max(accepted),
        samples=samples,
    )
    return result
