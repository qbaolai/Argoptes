"""Check visible features against explicit design data. Never realign by the test features."""

import csv
import re
from pathlib import Path

import cv2 as cv
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist

from eyes10 import check, frame, read, save, transform
from handoff import checked
from rangefit import hashes, label


def match(expected, actual, gate, margin):
    """Maximise cardinality then minimise total XY error. Test the best assignment without each selected pair."""
    n = len(expected)
    m = len(actual)
    d = cdist(expected, actual)
    cost = np.full((n, n + m), (n + 1) * gate, dtype=float)
    cost[:, :m] = np.where(d <= gate, d, np.inf)

    def solve():
        i, j = linear_sum_assignment(cost)
        return j, cost[i, j].sum()

    idx, best = solve()
    ambiguous = set()
    for i, j in enumerate(idx):
        if j >= m:
            continue
        cost[i, j] = np.inf
        alt, score = solve()
        cost[i, j] = d[i, j]
        if score - best <= margin + 1e-10:
            ambiguous.update(
                k for k in np.flatnonzero(idx != alt) if idx[k] < m or alt[k] < m
            )
    return {
        i: int(j) for i, j in enumerate(idx) if j < m and i not in ambiguous
    }, ambiguous


def clean_ids(items):
    ids = [x["id"] for x in items]
    check(
        all(
            isinstance(i, str) and re.fullmatch(r"[A-Za-z0-9_][a-zA-Z0-9_.-]{0,47}", i)
            for i in ids
        )
        and len(set(ids)) == len(ids),
        "Use unique short ASCII feature IDs",
    )
    return ids


def plane_canvas(doc, layout=None):
    # Reproject metric circles through each camera. Avoid stacking detector
    # labels and fused IDs on top of each other.
    source, k, d, _ = frame(doc["input"]["views"][0])
    img = source if k is None else cv.undistort(source, k, d)
    result = doc["result"]
    H = np.asarray(result["mm_to_px"])
    theta = np.linspace(0, 2 * np.pi, 289)
    unit = np.c_[np.cos(theta), np.sin(theta)]

    def curve(pos, diameter):
        xy = np.asarray(pos) + unit * (diameter / 2)
        den = xy @ H[2, :2] + H[2, 2]
        if min(den) * max(den) <= 0 or min(abs(den)) < 1e-9:
            return None
        uv = transform(xy, H)
        if np.max(np.abs(uv)) > 1e7:
            return None
        return np.rint(uv).astype(np.int32)

    if layout and layout.get("status") == "candidate":
        pts = curve(layout["center_mm"], layout["pcd_mm"])
        if pts is not None:
            cv.polylines(
                img,
                [pts[j : j + 4] for j in range(0, len(pts) - 1, 6)],
                False,
                (235, 98, 10),
                2,
                cv.LINE_AA,
            )
            cv.drawMarker(
                img,
                tuple(
                    np.rint(transform(np.array([layout["center_mm"]]), H)[0]).astype(
                        int
                    )
                ),
                (235, 98, 10),
                cv.MARKER_CROSS,
                28,
                2,
                cv.LINE_AA,
            )
    for rim in result["features"]:
        line = curve(rim["center_mm"], rim["diameter_mm"])
        if line is not None:
            cv.polylines(img, [line], True, (0, 155, 95), 2, cv.LINE_AA)
    return img


def draw(img, pos, text, ok):
    if img is None:
        return
    x, y = pos
    h, w = img.shape[:2]
    if not (0 <= x < w and 0 <= y < h):
        return
    color = (63, 245, 154) if ok else (60, 80, 255)
    a, b = round(x), round(y)
    cv.drawMarker(img, (a, b), color, cv.MARKER_DIAMOND, 18, 2, cv.LINE_AA)
    font = max(0.42, min(1, w / 1900))
    width = cv.getTextSize(text, 0, font, 1)[0][0]
    left = a + 12 if a > w / 2 else a - 12 - width
    loc = (
        int(max(3, min(left, w - width - 5))),
        int(np.clip(b + (-19 if b < h / 2 else 26), 24, h - 6)),
    )
    for c, t in [((15, 15, 15), 4), (color, 1)]:
        cv.putText(img, text, loc, 0, font, c, t, cv.LINE_AA)


def pattern(o, out):
    return _audit(o, out, fusion=True)


def compare_design(o, out):
    return _audit(o, out, fusion=False)


def _audit(o, out, *, fusion):
    refs = o["receipts"]
    check(
        isinstance(refs, list) and 1 <= len(refs) <= 10,
        "Supply 1-10 observation receipts",
    )
    limit = float(o["limit_mm"])
    check(0 < limit <= 100, "Use a finite positive review threshold in mm")
    docs = [checked(ref, out.parent, actions={"holes", "rig"}) for ref in refs]
    kind = docs[0]["result"]["action"]
    planar = kind == "holes"
    check(
        all(d["result"]["action"] == kind for d in docs),
        "Use one observation type per audit",
    )
    if fusion:
        check(
            planar and len(docs) >= 2 and not o.get("holes") and not o.get("distances"),
            "Use two or more plane observations without CAD constraints",
        )
    design = docs[0]["result"]["features"] if fusion else o.get("holes", [])
    constraints = o.get("distances", [])
    check(
        len(constraints) <= 256 and (planar or (not design and constraints)),
        "Provide up to 256 distances. Rig compares landmark distances only.",
    )
    if planar:
        check(
            o.get("same_xy_frame") is True and 1 <= len(design) <= 128,
            "Confirm common XY datum and handedness, provide 1-128 design holes",
        )
        xy = np.asarray([f["center_mm"] for f in design], float)
        ds = np.asarray([f["diameter_mm"] for f in design], float)
        check(
            xy.shape == (len(design), 2)
            and np.all(np.abs(xy) < 1e6)
            and ds.shape == (len(design),)
            and np.all((ds > 0) & (ds < 1e6)),
            "Invalid design coordinates or diameter",
        )
        gate = float(o["match_mm"])
        margin = float(o.get("ambiguity_mm", 0.1))
        check(
            limit <= gate <= 1000 and 0 <= margin < gate,
            "Set match_mm >= limit_mm and larger than ambiguity_mm",
        )
    ids = clean_ids(design)
    clean_ids(design + constraints)
    inconsistent = set()
    pair_ids = {}
    for q in constraints:
        pair = q["ids"]
        check(
            isinstance(pair, list)
            and len(pair) == 2
            and all(isinstance(i, str) for i in pair)
            and pair[0] != pair[1]
            and 0 < float(q["mm"]) < 1e6,
            "Use two distinct named points and a positive reference length",
        )
        key = tuple(sorted(pair))
        check(key not in pair_ids, "Repeated distance in design")
        pair_ids[key] = q["id"]
        if planar:
            check(set(pair) <= set(ids), "Use CAD hole IDs, not detector IDs")
            nominal = np.linalg.norm(xy[ids.index(pair[0])] - xy[ids.index(pair[1])])
            if abs(nominal - float(q["mm"])) > max(1e-6, limit * 0.01):
                inconsistent.add(q["id"])
    rows = []
    warnings = [
        "Visible-feature comparison only. Limits trigger review. This does not certify tolerances or edit CAD."
    ]
    if fusion:
        warnings = [
            "Repeated views can share print, datum, lens or surface bias. Verify scale independently. Rim identity and layout require review."
        ]
    if inconsistent:
        warnings.append(
            "Nominal distances disagree with CAD centers: "
            + ", ".join(sorted(inconsistent))
        )
    seen = set()
    geometries = []
    thumbnails = []
    obs_by_id = {}
    layers = 0
    for t, doc in enumerate(docs, 1):
        r = doc["result"]
        check(
            planar or r["status"] == "checks_passed",
            "Rig controls failed. Inspect the source report first.",
        )
        warnings.extend(r.get("issues", []))
        root = Path(r["report"]).parent
        for v in doc["input"]["views"]:
            # Compare decoded sensor inputs rather than hashes of overlays.
            from hashlib import sha256

            source = read(v["path"])
            key = sha256(source.tobytes()).digest()
            thumb = cv.resize(
                cv.cvtColor(source, cv.COLOR_BGR2GRAY),
                (128, 96),
                interpolation=cv.INTER_AREA,
            )
            check(
                not any(cv.absdiff(thumb, p).mean() < 0.2 for p in thumbnails),
                "Near-identical photo. Recapture from a different pose.",
            )
            thumbnails.append(thumb)
            check(
                key not in seen, "Repeated photo. One image cannot corroborate itself."
            )
            seen.add(key)
        layer = f"map{layers + 1}"

        def add(id, state, description, *, report_index=t, view_layer=layer, **fields):
            rows.append(
                {
                    "report_index": report_index,
                    "id": id,
                    "state": state,
                    "finding": description,
                    "layer": view_layer,
                    **fields,
                }
            )

        if planar:
            # Compare local maps up to translation, roll and digital zoom.
            # A second crop of the same view is not independent pose evidence.
            previous = docs[0]["result"].get("target_controls", docs[0]["input"])[
                "anchors"
            ]
            H = np.array(r["mm_to_px"])
            points = transform(np.asarray(previous)[:, 2:], H)
            points -= points.mean(0)
            points /= np.linalg.norm(points)
            shape = cdist(points, points)
            check(
                not any(
                    np.linalg.norm(prev - shape) / np.linalg.norm(shape) < 0.005
                    for prev in geometries
                ),
                "No independent plane pose. Change the viewing direction.",
            )
            geometries.append(shape)
            img = None if fusion else plane_canvas(doc)
            actual = r["features"]
            check(
                len(actual) <= 512, "Limit the inspected region to 512 rim candidates"
            )
            centers = np.asarray([f["center_mm"] for f in actual], float).reshape(-1, 2)
            matches, amb = match(xy, centers, gate, margin)
            uv = transform(xy, np.asarray(r["mm_to_px"]))
            measured = {}
            for i, name in enumerate(ids):
                if i not in matches:
                    state = "ambiguous" if i in amb else "unobserved"
                    add(
                        name,
                        state,
                        "Inspect correspondence"
                        if i in amb
                        else "No unique rim within search radius",
                    )
                    draw(img, uv[i], name + " ?", False)
                    continue
                j = matches[i]
                rim = actual[j]
                measured[name] = centers[j]
                dx, dy = centers[j] - xy[i]
                center_err = float(np.hypot(dx, dy))
                dd = float(rim["diameter_mm"] - ds[i])
                state = "flag" if max(abs(dd), center_err) > limit else "within_screen"
                if max(r["max_check_mm"], max(r["anchor_errors_mm"])) > limit:
                    state = "control_too_coarse"
                add(
                    name,
                    state,
                    f"XY {center_err:.3f}, dD {dd:+.3f}",
                    observed_id=rim["id"],
                    dx_mm=float(dx),
                    dy_mm=float(dy),
                    center_error_mm=center_err,
                    diameter_delta_mm=dd,
                )
                draw(
                    img,
                    uv[i],
                    name
                    if state == "within_screen"
                    else f"{name} XY {center_err:.2f} dD {dd:+.2f}",
                    state == "within_screen",
                )
                obs_by_id.setdefault(name, []).append(
                    np.r_[centers[j], rim["diameter_mm"]]
                )
            for j, f in enumerate(actual):
                if j not in matches.values():
                    add(
                        "candidate/" + f["id"],
                        "unassigned",
                        "Verify extra rim or uncertain correspondence",
                    )
                    draw(img, f["center_px"], "?", False)
        else:
            check(
                doc["input"]["views"][0]["state"]
                == docs[0]["input"]["views"][0]["state"],
                "Use the same physical assembly state",
            )
            approved = {tuple(sorted(d["ids"])): d for d in r["dimensions"]["lengths"]}
            check(
                set(pair_ids) <= approved.keys(),
                "Re-run rig with the requested distance before checking CAD",
            )
            measured = {k: np.asarray(p, float) for k, p in r["xyz_mm"].items()}
        if fusion:
            layers += 1
            continue
        distance_marks = []
        for q in constraints:
            a, b = q["ids"]
            if q["id"] in inconsistent:
                add(
                    q["id"],
                    "design_conflict",
                    "Design distance disagrees with nominal hole centers",
                )
                continue
            if a not in measured or b not in measured:
                add(q["id"], "unobserved", "Missing or ambiguous landmark")
                continue
            d = float(
                np.linalg.norm(measured[a] - measured[b])
                if planar
                else approved[tuple(sorted([a, b]))]["mm"]
            )
            err = d - float(q["mm"])
            state = "flag" if abs(err) > limit else "within_screen"
            if (
                max(r["max_check_mm"], max(r["anchor_errors_mm"]))
                if planar
                else r["limits"]["limit_mm"]
            ) > limit:
                state = "control_too_coarse"
            if not planar:
                common = [
                    j
                    for j, view in enumerate(doc["input"]["views"], 1)
                    if {a, b} <= set(view["points"])
                ]
                if not common:
                    add(q["id"], "unobserved", "No view contains both landmarks")
                    continue
                layer = f"map{layers + common[0]}"
            add(
                q["id"],
                state,
                f"Distance {d:.3f}, delta {err:+.3f}",
                view_layer=layer,
                distance_mm=d,
                distance_delta_mm=err,
            )
            distance_marks.append(
                (a, b, f"{q['id']} {err:+.2f}", state == "within_screen")
            )
            obs_by_id.setdefault(q["id"], []).append(np.array([d]))
        for j, v in enumerate(doc["input"]["views"], 1):
            if not planar:
                img = read(root / f"map{j}.png")
            for a, b, text, ok in distance_marks:
                if planar:
                    pts = transform(
                        np.array([measured[a], measured[b]]), np.asarray(r["mm_to_px"])
                    )
                else:
                    if a not in v["points"] or b not in v["points"]:
                        continue
                    pts = np.array([v["points"][a], v["points"][b]])
                cv.line(img, *np.rint(pts).astype("i"), (250, 180, 40), 1, cv.LINE_AA)
                draw(img, pts.mean(0), text, ok)
            layers += 1
            label(
                img,
                f"CAD comparison {t} | diamond = nominal XY or distance midpoint | review {limit:g} mm",
            )
            save(out, f"map{layers}.png", img)
    # Do not average away opposite signed discrepancies near a limit.
    conflicts = []
    for key, series in obs_by_id.items():
        if len(series) < 2:
            continue
        arr = np.array(series)
        span = float(np.ptp(arr[:, -1]))
        if arr.shape[1] > 1:
            span = max(span, float(cdist(arr[:, :2], arr[:, :2]).max()))
        if span > limit:
            conflicts.append(key)
    if conflicts:
        warnings.append("Views disagree: " + ", ".join(conflicts))
        for row in rows:
            if row["id"] in conflicts and row["state"] == "within_screen":
                row["state"] = "view_conflict"
    flagged = any(row["state"] != "within_screen" for row in rows)
    if fusion:
        return _fuse(out, docs, refs, ids, rows, obs_by_id, warnings, limit, flagged)
    if conflicts or inconsistent:
        for index in range(1, layers + 1):
            name = f"map{index}.png"
            page = read(out / name)
            cv.rectangle(
                page,
                (0, 0),
                (page.shape[1], int(65 * max(0.45, page.shape[1] / 1750))),
                (40, 36, 125),
                -1,
            )
            label(
                page, "REVIEW | conflict across views or design dimensions | check CSV"
            )
            save(out, name, page)
    if len(docs) == 1:
        warnings.append("Only one observation report. No separate repeat check.")
    with (out / "comparison.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(
            f, fieldnames=list(dict.fromkeys(k for row in rows for k in row))
        )
        writer.writeheader()
        writer.writerows(rows)
    return {
        "status": "review",
        "issues": list(dict.fromkeys(warnings)),
        "comparisons": rows,
        "conflicts": conflicts,
        "reason": "CHECK_DISCREPANCIES"
        if flagged
        else ("SINGLE_OBSERVATION" if len(docs) == 1 else "SCREEN_CONSISTENT"),
        "next_action": "Review flagged features against fresh measurements."
        if flagged
        else "Confirm physical datums and inspect hidden geometry separately.",
        "output_sha256": hashes(out),
    }


def _fuse(out, docs, refs, ids, rows, series, warnings, limit, flagged):
    from bolt_layout import infer_layout

    features = []
    by_id = {name: [r for r in rows if r["id"] == name] for name in ids}
    with (out / "pattern.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "id",
                "X_mm",
                "Y_mm",
                "diameter_mm",
                "xy_span_mm",
                "diameter_span_mm",
                "map_order_ids",
            ]
        )
        for name, observations in by_id.items():
            if len(observations) != len(docs) or any(
                r["state"] != "within_screen" for r in observations
            ):
                continue
            data = np.asarray(series[name])
            x, y, d = data.mean(axis=0).tolist()
            xy_span = float(cdist(data[:, :2], data[:, :2]).max())
            d_span = float(np.ptp(data[:, 2]))
            sources = [r["observed_id"] for r in observations]
            writer.writerow([name, x, y, d, xy_span, d_span, " ".join(sources)])
            features.append(
                {
                    "id": name,
                    "center_mm": [x, y],
                    "diameter_mm": d,
                    "xy_span_mm": xy_span,
                    "diameter_span_mm": d_span,
                    "observed_ids": sources,
                    "layers": [r["layer"] for r in observations],
                }
            )
    with (out / "correspondence.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(
            f, fieldnames=list(dict.fromkeys(k for row in rows for k in row))
        )
        writer.writeheader()
        writer.writerows(rows)
    layout = (
        infer_layout(features, limit)
        if not flagged
        else {"status": "unresolved", "reason": "INCOMPLETE_OR_CONFLICTING"}
    )
    if flagged:
        warnings.append(
            "Some rims are unassigned, missing or inconsistent. See correspondence.csv. No complete layout inferred."
        )
    if layout["status"] == "candidate":
        warnings.append(
            f"Candidate only: {layout['station_count']} observed stations on PCD {layout['pcd_mm']:.3f} mm. Confirm hidden stations and design intent."
        )
    by_source = {f["id"]: f for f in features}
    for i, doc in enumerate(docs, 1):
        r = doc["result"]
        img = plane_canvas(doc, layout)
        lookup = {
            row["observed_id"]: row["id"]
            for row in rows
            if row["report_index"] == i and "observed_id" in row
        }
        for rim in r["features"]:
            name = lookup.get(rim["id"])
            good = name in by_source
            caption = (
                f"{name} D {by_source[name]['diameter_mm']:.3f}"
                if good
                else "unconfirmed"
            )
            pt = rim["center_px"]
            draw(img, pt, caption, good)
            if good and i == 1:
                by_source[name]["center_px"] = pt
        note = (
            f"candidate PCD {layout['pcd_mm']:.3f} mm"
            if layout["status"] == "candidate"
            else "no layout inferred"
        )
        label(
            img,
            f"View {i}/{len(docs)} | {len(features)} repeated rims | mean D in mm | {note}",
        )
        save(out, f"map{i}.png", img)
    return {
        "status": "review",
        "scope": "checked_plane_only",
        "features": features,
        "parent_receipts": [
            {"report": ref["report"], "sha256": ref["sha256"]} for ref in refs
        ],
        "layout": layout,
        "issues": list(dict.fromkeys(warnings)),
        "reason": "PARTIAL_OR_CONFLICT" if flagged else "REPEATED_RIMS",
        "output_sha256": hashes(out),
    }
