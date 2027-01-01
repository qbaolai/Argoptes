"""Conditional range from magnification changes of a supported circular barrel."""

import hashlib

import cv2 as cv
import numpy as np

from cylinder import solve
from eyes10 import check, inside, points, read, save
from multiscale import draw, multiple


def hashes(out):
    return {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in out.iterdir()
        if p.suffix in (".csv", ".png")
    }


def matrix(w, h, f):
    return np.array([[f, 0, (w - 1) / 2], [0, f, (h - 1) / 2], [0, 0, 1.0]])


def label(im, msg):
    s = max(0.45, im.shape[1] / 1750)
    cv.putText(im, msg, (8, int(40 * s)), 0, s, (0, 0, 0), 6, cv.LINE_AA)
    cv.putText(im, msg, (8, int(40 * s)), 0, s, (255, 255, 255), 2, cv.LINE_AA)


def rangefit(o, out):
    from graduations import auto, pose

    views = o["views"]
    inferred = all("tick_mm" in v for v in views)
    check(
        1 <= len(views) <= 12
        and o.get("supported") is True
        and (inferred or o.get("frontoparallel") is True),
        "Confirm contact and frontoparallel view",
    )
    check(
        len(views) == 1 or o.get("shared_lens_and_barrel") is True,
        "Confirm same framing model and barrel",
    )
    a, b = o.get("focal_ratios", [0.45, 3])
    check(0.05 <= a < b <= 20, "Invalid focal range")
    grid = np.geomspace(a, b, 81)
    pending = []
    data = []
    seen = set()
    issues = [
        "Scenario sweep only. Centered pinhole, negligible distortion, parallel support and image planes."
    ]
    if inferred:
        issues[0] = "Conditional ruler pose. Verify tick pitch and transverse tilt."
    for i, v in enumerate(views, 1):
        im = read(v["path"])
        h, w = im.shape[:2]
        digest = hashlib.sha256(im.tobytes()).digest()
        check(digest not in seen, "Repeated image")
        seen.add(digest)
        if inferred:
            cal = auto(im, v, out, i)
            decision=cal["decision"]
            if decision["state"] != "conditional":
                issues.append("Ruler scale unresolved: "+decision["reason"])
            cal["pose_modes"] = []
        else:
            _, cal = multiple(im, v["references"])
            draw(im, cal)
        s = cal["scale_px_per_mm"]
        offset = float(v["ruler_height_mm"])
        check(0 <= offset < 1e4, "Invalid ruler elevation")
        sides = [points(p, 3, 2) for p in v["sides"]]
        check(len(sides) == 2, "Two sides required")
        inside(np.vstack(sides), w, h)
        for end in v.get("ends", []) or []:
            line = points(end["line"], 2, 2)
            inside(line, w, h)
            cv.polylines(
                im, [np.rint(line).astype("i")], False, (255, 100, 255), 3, cv.LINE_AA
            )
        rows = []
        for ratio in grid:
            f = ratio * max(h, w)
            K = matrix(w, h, f)
            R, C = np.eye(3), np.array([0, 0, -f / s - offset])
            if inferred:
                R, C, mode = pose(cal, K, offset)
                cal["pose_modes"].append(mode)
            row = solve(
                sides,
                K,
                np.zeros(5),
                R,
                C,
                v.get("ends"),
            )
            rows.append(row)
            issues.extend(row["issues"])
        if inferred:
            cal["projective_pass_count"] = sum(
                int(r["peak_px"] <= 2 and r["unconstrained_tilt_deg"] <= 3)
                for r in rows
            )
        pending.append((im, cal, rows, sides, offset, v))
    fallback = inferred and any(
        c["projective_pass_count"] < len(grid) / 2 for _, c, *_ in pending
    )
    if fallback:
        issues.append(
            "At least one view failed most pose checks. Shared overhead sensitivity model only."
        )
    for im, cal, rows, sides, offset, v in pending:
        h, w = im.shape[:2]
        s = cal["scale_px_per_mm"]
        if inferred:
            if fallback:
                # Preserve the failed model for audit, avoid reporting it as a measurement.
                cal["rejected_projection"] = [
                    {
                        k: r[k]
                        for k in (
                            "diameter_mm",
                            "peak_px",
                            "unconstrained_tilt_deg",
                            "support_distance_mm",
                            "length_mm",
                        )
                        if k in r
                    }
                    for r in rows
                ]
                s = cal["linear_scale_px_per_mm"]
                rows = []
                for ratio in grid:
                    f = ratio * max(h, w)
                    row = solve(
                        sides,
                        matrix(w, h, f),
                        np.zeros(5),
                        np.eye(3),
                        np.array([0, 0, -f / s - offset]),
                        v.get("ends"),
                    )
                    rows.append(row)
                    issues.extend(row["issues"])
            cal["applied_scale_px_per_mm"] = s
        for side, mask in zip(sides, rows[0]["accepted"]):
            for p, ok in zip(side, mask):
                cv.circle(
                    im,
                    tuple(np.rint(p).astype(int)),
                    4,
                    (255, 255, 0) if ok else (0, 0, 255),
                    -1,
                )
        mids = [
            np.mean(side[np.array(mask)], axis=0)
            for side, mask in zip(sides, rows[0]["accepted"])
        ]
        cv.line(
            im,
            *[tuple(np.rint(m).astype(int)) for m in mids],
            (255, 255, 0),
            2,
            cv.LINE_AA,
        )
        diam = np.array([r["diameter_mm"] for r in rows])
        noise = np.hypot(
            1 / s, np.median(diam) * max(0.003, cal["spread"], 1 / cal["shortest_px"])
        )
        data.append((im, cal, rows, diam, noise))
    D = np.stack([t[3] for t in data])
    weights = np.array([t[4] ** -2 for t in data])
    mean = np.average(D, axis=0, weights=weights)
    score = weights @ ((D - mean) ** 2)
    best = int(score.argmin())
    plausible = score <= score.min() + 3.84
    fit = None
    if (
        plausible[0]
        or plausible[-1]
        or score.min() > 4 * max(1, len(data) - 1)
        or len(set(issues)) > 1
        or np.count_nonzero(np.diff(plausible)) != 2
    ):
        issues.append(
            "Unresolved focal length or inconsistent data. Showing full assumed sweep."
        )
        plausible[:] = True
    else:
        fit = {
            "focal_ratio": float(grid[best]),
            "diameter_mm": float(mean[best]),
            "support_mm": [t[2][best]["support_distance_mm"] for t in data],
        }
    cols = [grid, score, mean]
    names = ["focal_over_long_side", "score", "shared_D_mm"]
    summaries = []
    for i, (im, cal, rows, diam, noise) in enumerate(data, 1):
        bounds = {}
        if inferred:
            for field in ("peak_px", "unconstrained_tilt_deg"):
                names.append(f"v{i}_{field}")
                cols.append([r[field] for r in rows])
            names.append(f"v{i}_geometry_pass")
            cols.append(
                [
                    int(r["peak_px"] <= 2 and r["unconstrained_tilt_deg"] <= 3)
                    for r in rows
                ]
            )
            cal["geometry_pass_count"] = sum(
                int(r["peak_px"] <= 2 and r["unconstrained_tilt_deg"] <= 3)
                for r in rows
            )
            cal["scenario_count"] = len(rows)
        for k in ("support_distance_mm", "diameter_mm", "length_mm"):
            if k in rows[0]:
                arr = np.array([r[k] for r in rows])
                cols.append(arr)
                names.append(f"v{i}_{k}")
                bounds[k] = [float(arr[plausible].min()), float(arr[plausible].max())]
        low, high = bounds["diameter_mm"]
        label(
            im,
            f"Conditional D {low:.2f}-{high:.2f} mm | {cal.get('applied_scale_px_per_mm', cal['scale_px_per_mm']):.2f} px/mm",
        )
        summaries.append(
            {
                "map": save(out, f"map{i}.png", im),
                "scale": cal,
                "bounds": bounds,
                "accepted_at_first_ratio": rows[0]["accepted"],
                "noise_mm": float(noise),
            }
        )
    np.savetxt(
        out / "profile.csv",
        np.column_stack(cols),
        delimiter=",",
        header=",".join(names),
        comments="",
    )
    ratio=max(t[1]["scale_px_per_mm"] for t in data)/min(t[1]["scale_px_per_mm"] for t in data)
    conflicts=[t[1]["decision"] for t in data if inferred and t[1]["decision"]["state"]!="conditional"]
    reason="MODEL_DEPENDENT" if fit else "DEPTH_UNRESOLVED"
    advice="Check barrel diameter directly, or measure a second reference elevation."
    if conflicts:
        reason,advice=conflicts[0]["reason"],conflicts[0]["next"]
    elif fallback:
        advice="Check transverse tilt and side points before a new pose. Use a rigid step reference or a direct diameter."
    elif not fit and ratio<1.2:
        advice="Move closer with the same lens and native resolution. Keep both flanks in view and compare ruler magnification."
    return {
        "fallback":bool(fallback),
        "magnification_ratio":float(ratio),
        "reason":reason,
        "next_action":advice,
        "status": "review",
        "issues": sorted(set(issues)),
        "estimate": fit,
        "views": summaries,
        "output_sha256": hashes(out),
    }
