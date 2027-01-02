"""Human-selected regions. The rectangle is search support, never a dimension."""

import math

import cv2 as cv
import numpy as np

import video_metric
from video_axes import axes
from video_source import read, save, write_json


def requested(options, scan):
    regions = options.get("details", [])
    if not isinstance(regions, list) or len(regions) > 48:
        raise ValueError("Use at most 48 detail regions per capture")
    frames = set()
    for q in regions:
        i = q["frame"]
        if type(i) != int or not 0 <= i < len(scan["frames"]):
            raise ValueError("Detail frame outside capture")
        l, t, r, b = q["roi"]
        if not all(
            type(x) in (float, int) and math.isfinite(x) for x in q["roi"]
        ) or not (0 <= l < r <= 1 and 0 <= t < b <= 1):
            raise ValueError("Use normalized left, top, right, bottom for each detail")
        if not isinstance(q.get("label", ""), str) or len(q.get("label", "")) > 80:
            raise ValueError("Expected short detail label")
        if "follow_frames" in q and (
            type(q["follow_frames"]) is not int or not 1 <= q["follow_frames"] <= 60
        ):
            raise ValueError("follow_frames must be an integer from 1 to 60")
        # Bind to an appearance, not a reusable product number. If edited
        # away or split off, unassign it until the next explicit review.
        frames.add(i)
    return frames


def inspect_details(options, scan, out, callback):
    reports = []
    for index, q in enumerate(options.get("details", []), 1):
        callback()
        i = q["frame"]
        image_path = f"Views/{i:08}.png"
        im = read(out / image_path)
        h, w = im.shape[:2]
        x, y, X, Y = np.rint(
            np.asarray(q["roi"]) * [w - 1, h - 1, w - 1, h - 1]
        ).astype(int)
        if min(X - x, Y - y) < 16:
            raise ValueError("Select a larger detail region")
        support = [[x, y], [X, y], [X, Y], [x, Y]]
        cal = (
            video_metric.board(im, options)
            if options.get("board") not in (False, "none")
            else None
        )
        result = axes(
            {
                "image": im,
                "polygon": support,
                "calibration": cal,
                "markers": scan["frames"][i]["markers"],
                "grid": scan["frames"][i]["grid"],
            }
        )
        appearance = next(
            (
                s
                for s in scan["segments"]
                if s["id"] == q.get("appearance")
                and not s.get("exclude")
                and s["first"] <= i <= s["last"]
            ),
            None,
        )
        path = out / "Details"
        path.mkdir(exist_ok=True)
        overlay = f"Details/D{index:03}-{i:08}.jpg"
        evidence = overlay[:-4] + ".json"
        confidence = "operator_roi"
        pad = max(1, round(max(h, w) / 1300))
        cv.rectangle(im, (x, y), (X, Y), (255, 201, 95), pad, cv.LINE_AA)
        for j, edge in enumerate(result["segments"]):
            a, b = np.rint([edge["a"], edge["b"]]).astype("int32")
            cv.line(im, a, b, (210, 90, 240), pad + 2, cv.LINE_AA)
            cv.putText(
                im,
                str(j + 1),
                tuple((a + b) // 2),
                0,
                0.55 * pad,
                (35, 254, 230),
                2 * pad,
                cv.LINE_AA,
            )
        rows = [f"#{i}    MANUAL SEARCH REGION / 2D AXES ONLY"]
        rows.extend(
            f"{r['i'] + 1} - {r['j'] + 1}   {r['angle_deg']:.2f} deg   (image)"
            for r in result["angles"]
        )
        if not result["angles"]:
            rows.append(
                "Board edges unresolved"
                if "UNREGISTERED_GRID" in result["warnings"]
                else "No supported angle"
            )
        for j, text in enumerate(rows):
            point = (8 * pad, 20 * pad * (j + 1))
            cv.putText(
                im, text, point, 0, 0.52 * pad, (18, 19, 19), 3 * pad, cv.LINE_AA
            )
            cv.putText(im, text, point, 0, 0.52 * pad, (133, 243, 237), pad, cv.LINE_AA)
        save(out / overlay, im)
        summary = {
            "frame": i,
            "label": q.get("label", ""),
            "time_s": scan["frames"][i]["time_s"],
            "origin": confidence,
            "roi": q["roi"],
            "appearance": appearance["id"] if appearance else None,
            "product": appearance["product"] if appearance else None,
            "original": image_path,
            "overlay": overlay,
            "evidence": evidence,
            "warnings": result["warnings"],
            "axes_deg": [x["angle_deg"] for x in result["angles"]],
            "conditional": False,
        }
        if "follow_frames" in q:
            from video_follow import follow

            summary["follow"] = follow(
                q, appearance, result, (w, h), scan["frames"], out, index, callback
            )
        write_json(
            out / evidence,
            dict(**summary, axes=result, scope="image_only", cad_write=False),
        )
        reports.append(summary)
    return reports
