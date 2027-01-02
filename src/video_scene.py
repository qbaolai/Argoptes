"""Local foreground separation, appearance tracking and view selection."""

import math
from functools import lru_cache
from itertools import pairwise

import cv2 as cv
import numpy as np
from scipy.optimize import linear_sum_assignment


@lru_cache(8)
def _template(size, ratio, legacy):
    d = cv.aruco.getPredefinedDictionary(cv.aruco.DICT_4X4_50)
    board = cv.aruco.CharucoBoard(size, 1.0, ratio, d)
    board.setLegacyPattern(legacy)
    template = board.generateImage((size[0] * 96, size[1] * 96))
    return template, np.array(board.getObjPoints())[:, :, :2] * 96


def _mask_hands(image):
    # Downweight warm regions connected to a border rather than removing
    # all warm-coloured objects (brass, wood, paint).
    hue, sat, val = cv.split(cv.cvtColor(image, cv.COLOR_BGR2HSV))
    warm = (
        ((hue <= 23) | (hue > 174)) & (sat >= 41) & (sat < 195) & (val > 52)
    ).astype("uint8")
    count, labels, stats, _ = cv.connectedComponentsWithStats(
        cv.morphologyEx(warm, cv.MORPH_CLOSE, np.ones((7, 7), "uint8"))
    )
    border = np.unique(
        np.concatenate((labels[0], labels[-1], labels[:, 0], labels[:, -1]))
    )
    keep = np.zeros(count, "uint8")
    keep[border] = stats[border, 4] > 0.002 * warm.size
    keep[0] = 0
    return cv.dilate(keep[labels], np.ones((9, 9), "uint8"))


def _board_mask(gray, corners, ids, cfg, hand):
    size = tuple(cfg.get("size", (7, 10)))
    ratio = cfg.get("marker_mm", 16) / cfg.get("square_mm", 24)
    if not (
        len(size) == 2
        and all(type(n) == int and 3 <= n <= 20 for n in size)
        and size[0] * size[1] <= 100
        and 0 < ratio < 1
    ):
        raise ValueError("Invalid board")
    pattern, obj = _template(size, ratio, cfg.get("legacy") is True)
    use = ids < len(obj)
    if use.sum() < 1 or (
        use.sum() == 1 and cv.contourArea(corners[0]) < 0.02 * gray.size
    ):
        return None
    a = obj[ids[use]].reshape(-1, 2)
    b = np.array(corners)[use].reshape(-1, 2)
    M, ok = cv.findHomography(a, b, cv.RANSAC, 3)
    if M is None or ok.mean() < 0.65 or ok.sum() < min(8, len(a)):
        return None
    expected = cv.warpPerspective(
        pattern, M, gray.shape[::-1], flags=cv.INTER_NEAREST, borderValue=127
    )
    band = np.ones((5, 5), "uint8")
    dark = cv.dilate(expected, band) == 0
    light = cv.erode(expected, band) == 255
    if min(light.sum(), dark.sum()) < gray.size * 0.03:
        return None
    low = float(np.median(gray[dark]))
    high = float(np.median(gray[light]))
    if high - low < 55:
        return None
    diff = high - low
    # Veto a wrong grid registration, even if marker IDs individually matched.
    residual = (dark & (gray > low + 0.19 * diff)) | (
        light & (gray < high - 0.26 * diff)
    )
    if (residual & (hand == 0)).sum() > 0.34 * (dark.sum() + light.sum()):
        return None
    # A cast shadow retains the grid geometry. Seek object edges elsewhere
    # than the expected pattern, also preserving thin polished attachments.
    seam = (~(light | dark)).astype("uint8")
    edges = (cv.Canny(gray, 38, 90) > 0) & (cv.dilate(seam, band) == 0)
    edges &= hand == 0
    residual &= cv.dilate(edges.astype("uint8"), np.ones((35, 35), "uint8")) > 0
    residual |= cv.dilate(edges.astype("uint8"), np.ones((2, 2), "uint8")) > 0
    # Flat neutral surfaces can obscure the *entire* grid. Recover their
    # interior from the local black/white envelope, within the printed sheet.
    side = int(np.median(np.sqrt([cv.contourArea(c) for c in corners])))
    if side >= 12 and use.sum() >= 8 and hand.mean() < 0.015:
        avg = cv.GaussianBlur(gray, (5, 5), 1.1)
        span = min(401, side * 3 | 1)
        patch = np.ones((span, span), "uint8")
        lo = cv.erode(avg, patch).astype("f")
        hi = cv.dilate(avg, patch).astype("f")
        rng = hi - lo
        flat = (cv.dilate(avg, band) - cv.erode(avg, band) < 18) & (expected != 127)
        flat &= (rng > 0.55 * diff) & (avg > lo + 0.12 * rng) & (avg < hi - 0.125 * rng)
        interior = cv.morphologyEx(
            flat.astype("uint8"), cv.MORPH_OPEN, np.ones((7, 7), "uint8")
        )
        # Don't fill shadows, image borders, or irregular mechanical objects.
        compact = np.zeros_like(interior)
        for c in cv.findContours(interior, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)[0]:
            area = cv.contourArea(c)
            if not 0.002 * gray.size < area < 0.28 * gray.size:
                continue
            rect = cv.minAreaRect(c)[1]
            q = cv.approxPolyDP(c, 0.035 * cv.arcLength(c, True), True)
            if (
                len(q) == 4
                and cv.isContourConvex(q)
                and min(rect) > 10
                and area > 0.82 * np.prod(rect)
            ):
                # A faded printed square is not a plate. The mask must
                # actually replace both white and black parts of the template.
                x, y, w, h = cv.boundingRect(c)
                region = np.zeros((h, w), "uint8")
                cv.drawContours(region, [c], 0, 1, cv.FILLED, offset=(-x, -y))
                visible = region.astype(bool)
                if (
                    min(
                        np.mean(t[y : y + h, x : x + w][visible]) for t in (dark, light)
                    )
                    >= 0.07
                ):
                    compact[y : y + h, x : x + w] |= region
        residual |= cv.dilate(compact, band) > 0
    return residual


def _generic(image, corners):
    """Distance from robust sampling of the background along the image boundary."""
    lab = cv.cvtColor(image, cv.COLOR_BGR2LAB)
    h, w = lab.shape[:2]
    border = np.vstack(
        (
            lab[:3].reshape(-1, 3),
            lab[-3:].reshape(-1, 3),
            lab[:, :3].reshape(-1, 3),
            lab[:, -3:].reshape(-1, 3),
        )
    )
    colors = np.median(
        np.array_split(border[: len(border) // 12 * 12], 12), axis=1
    ).astype("uint8")
    mask = np.ones((h, w), "uint8")
    for color in np.unique(colors // 8, axis=0) * 8 + 4:
        tol = np.array([32, 16, 16])
        mask[
            cv.inRange(
                lab, (color - tol).astype("int32"), (color + tol).astype("int32")
            )
            > 0
        ] = 0
    for c in corners:
        cv.fillConvexPoly(mask, np.round(c[0]).astype("int32"), 0)
    return mask > 0


def detect(image, options):
    """Return appearance proposals, without inferring identity or physical units."""
    h, w = image.shape[:2]
    gray = cv.cvtColor(image, cv.COLOR_BGR2GRAY)
    detector = cv.aruco.ArucoDetector(
        cv.aruco.getPredefinedDictionary(cv.aruco.DICT_4X4_50)
    )
    corners, ids, _ = detector.detectMarkers(gray)
    ids = ids.ravel() if ids is not None else np.empty(0, int)
    hand = _mask_hands(image)
    mask = (
        _board_mask(gray, corners, ids, options.get("charuco", {}), hand)
        if options.get("board") not in (False, "none") and len(ids) >= 1
        else None
    )
    grid = mask is not None
    refs = [
        c for i, c in zip(ids, corners) if i not in options.get("identity_tags", [])
    ]
    if (
        not grid
        and (
            len(refs) >= 2 or len(refs) == 1 and cv.contourArea(refs[0]) > 0.02 * w * h
        )
        and options.get("board") not in (False, "none")
    ):
        return [], {
            "markers": len(ids),
            "grid": False,
            "hand": round(float(hand.mean()), 4),
        }
    if not grid:
        mask = _generic(image, corners)
    if grid:
        # HSV saturation alone treats very dark, slightly noisy pixels as
        # vivid colours. Require an absolute chroma signal too.
        _, sat, val = cv.split(cv.cvtColor(image, cv.COLOR_BGR2HSV))
        mask |= (sat > 65) & (val.astype("uint16") * sat >= 255 * 36)
    if options.get("hand_filter", True):
        mask[hand > 0] = False
    support = mask.astype("uint8")
    size = max(3, (round(max(h, w) * (0.008 if grid else 0.004)) // 2) * 2 + 1)
    kernel = cv.getStructuringElement(cv.MORPH_ELLIPSE, (size, size))
    mask = cv.morphologyEx(support, cv.MORPH_CLOSE, kernel)
    mask = cv.morphologyEx(mask, cv.MORPH_OPEN, np.ones((3, 3), "uint8"))
    regions = cv.findContours(mask, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)[0]
    detail = cv.Laplacian(gray, cv.CV_32F)
    hints = {"markers": len(ids), "grid": grid, "hand": round(float(hand.mean()), 4)}
    if options.get("preview_boxes") and len(corners):
        hints["references"] = [(c[0].mean(0) / [w, h]).tolist() for c in corners]
    proposals = []
    for c in sorted(regions, key=cv.contourArea, reverse=True)[:18]:
        area = cv.contourArea(c)
        if (
            area < (0.0014 if grid and hints["hand"] > 0.05 else 0.0027) * w * h
            or area > 0.62 * w * h
        ):
            continue
        x, y, u, v = cv.boundingRect(c)
        clipped = x < 3 or y < 3 or x + u >= w - 3 or y + v >= h - 3
        if clipped and (
            u > 0.85 * w or v > 0.85 * h or grid and max(u, v) < 0.3 * max(w, h)
        ):
            continue
        sl = np.s_[y : y + v, x : x + u]
        roi = np.zeros((v, u), "uint8")
        cv.fillPoly(roi, [c.astype("int32")], 1, offset=(-x, -y))
        valid = (roi & support[sl]).astype(bool)
        pixels = int(valid.sum())
        if pixels < 0.00085 * w * h:
            continue
        color = np.median(image[sl][valid][::3], axis=0)
        sharpness = float(np.mean(detail[sl][valid] ** 2))
        adjacent = bool(
            np.any(hand[max(0, y - 10) : y + v + 10, max(0, x - 10) : x + u + 10])
        )
        center = np.array([x + u / 2, y + v / 2])
        centrality = 1.0 - float(np.linalg.norm(center / [w, h] - 0.5))
        rect = cv.minAreaRect(c)[1]
        aspect = max(rect) / max(1.0, min(rect))
        fill = float(area / max(1.0, rect[0] * rect[1]))
        score = (
            (pixels**0.55)
            * centrality
            * (0.24 if clipped else 1)
            * (0.79 if adjacent else 1)
        )
        if grid and len(ids) < 4 and (pixels < 0.014 * w * h or fill < 0.16):
            continue
        if grid and (aspect > 22 or min(rect) < 4):
            continue
        poly = cv.approxPolyDP(c, max(0.9, max(h, w) / 1000), True)[:, 0]
        if len(poly) < 3:
            continue
        proposals.append(
            {
                "bbox": [x, y, u, v],
                "polygon": poly.tolist(),
                "area": area,
                "color": color.tolist(),
                "aspect": aspect,
                "fill": fill,
                "clipped": clipped,
                "hand_near": adjacent,
                "sharpness": round(sharpness, 2),
                "score": score,
            }
        )
    proposals.sort(key=lambda r: -r["score"])
    # Suppress fragments of reflections close to the main contour.
    good = []
    for p in proposals:
        if p["score"] < proposals[0]["score"] * 0.24:
            continue
        if any(_overlap(p, q, 0.055) > 0 and p["area"] < 0.4 * q["area"] for q in good):
            continue
        # Suppress competing fragments near the same fingers.
        if (
            grid
            and hints["hand"] > 0.01
            and good
            and p["hand_near"]
            and good[0]["hand_near"]
            and _overlap(good[0], p, 0.30) > 0
        ):
            continue
        good.append(p)
        if len(good) == 6:
            break
    # Optional physical item tags are distinct from board markers. Only
    # markers enclosed by the silhouette can identify a track.
    for p in good:
        tag_ids = [
            int(i)
            for i, c in zip(ids, corners)
            if int(i) in options.get("identity_tags", [])
            and all(
                cv.pointPolygonTest(np.asarray(p["polygon"], "f"), tuple(pt), False) > 0
                for pt in c[0]
            )
        ]
        if len(tag_ids) == 1:
            p["tag"] = tag_ids[0]
        elif tag_ids:
            # Includes two visible copies of the same physical identifier.
            p.update(tag_conflict=True, conflicting_tags=sorted(tag_ids))
    return good, hints


def _overlap(p, q, pad=0):
    a, b, w, h = p["bbox"]
    x, y, u, v = q["bbox"]
    d = max(u, v, w, h) * pad
    area = max(0, min(a + w, x + u) - max(a, x) + d) * max(
        0, min(b + h, y + v) - max(b, y) + d
    )
    return area / (w * h + u * v - area + 1e-6)


def _distance(p, q):
    color = np.array(p["color"]) - q["color"]
    chroma = float(np.linalg.norm(color - color.mean())) / 125
    tone = abs(float(color.mean())) / 190
    shape = abs(math.log(p["aspect"] / q["aspect"]))
    area = abs(math.log(p["area"] / q["area"]))
    return (
        chroma
        + 0.65 * tone
        + 0.28 * shape
        + 0.12 * area
        + 0.3 * abs(p["fill"] - q["fill"])
    )


def _has_tag(rows):
    return any(r.get("tag") is not None or r.get("tag_conflict") for r in rows)


def _split_colour_change(segment):
    """Two stable, visibly different colours can reveal a cut at the same location.

    Treat this as a proposed boundary only. A two-sided part or a change in
    coloured light may require the operator to join the appearances again.
    """
    rows = segment["rows"]
    if len(rows) < 6 or rows[0]["time_s"] is None or _has_tag(rows):
        return [segment]
    colours = np.asarray([r["color"] for r in rows], float)
    totals = colours.sum(1, keepdims=True)
    chroma = colours / np.maximum(totals, 1)
    transitions = (
        np.flatnonzero(np.linalg.norm(np.diff(chroma, axis=0), axis=1) > 0.2) + 1
    )
    starts = [0]
    for i in transitions.tolist():
        if i - starts[-1] < 3 or len(rows) - i < 3:
            continue
        local = rows[i - 3 : i + 3]
        if (
            any(
                r.get("hand_near") or r.get("clipped") or r.get("hand", 0) > 0.02
                for r in local
            )
            or local[-1]["frame"] - local[0]["frame"] != 5
            or totals[i - 3 : i + 3].min() < 90
        ):
            continue
        block = chroma[i - 3 : i + 3].reshape(2, 3, 3)
        centers = np.median(block, axis=1)
        if (
            np.linalg.norm(block - centers[:, None], axis=2).max() > 0.055
            or np.linalg.norm(centers[0] - centers[1]) <= 0.2
            or np.std(colours[i] - colours[i - 1]) < 28
        ):
            continue
        starts.append(i)
    if len(starts) == 1:
        return [segment]
    return [
        dict(
            segment, rows=rows[i:j], boundary="appearance_colour_change" if i else None
        )
        for i, j in pairwise([*starts, len(rows)])
    ]


class Tracker:
    """Assignment is one-to-one within a frame. Occlusion breaks evidence."""

    def __init__(self):
        self.segments = []
        self.active = []

    def add(self, i, t, detections, hints):
        if t is None:
            self.active = []
        else:
            self.active = [
                s
                for s in self.active
                if t - s["rows"][-1]["time_s"]
                < (0.56 if hints["hand"] > 0.03 else 0.16)
            ]
        # A temporarily hidden tag must not allow two known IDs onto one track.
        active_tags = {s["observed_tag"] for s in self.active if "observed_tag" in s}
        edges = np.zeros((len(self.active), len(detections)))
        for j, s in enumerate(self.active):
            p = s["rows"][-1]
            known = s.get("observed_tag")
            for k, q in enumerate(detections):
                tag = q.get("tag")
                if (
                    tag is not None
                    and tag != known
                    and (known is not None or tag in active_tags)
                ):
                    edges[j, k] = 10
                    continue
                delta = _distance(p, q)
                iou = _overlap(p, q)
                if q.get("hand_near") or p.get("hand_near") or hints["hand"] > 0.02:
                    shift = np.linalg.norm(
                        np.array(p["bbox"][:2])
                        + np.array(p["bbox"][2:]) / 2
                        - np.array(q["bbox"][:2])
                        - np.array(q["bbox"][2:]) / 2
                    )
                    chroma = np.std(np.array(p["color"]) - q["color"])
                    if chroma < 23 and (iou > 0.03 or shift < max(p["bbox"][2:]) * 0.6):
                        edges[j, k] = min(
                            0.86, delta * 0.31 + 0.52 * (1 - iou)
                        ) + 0.15 / (len(s["rows"]))
                        continue
                edges[j, k] = (
                    delta + 0.68 * (1 - iou)
                    if delta < 0.9 and (iou > 0.04 or delta < 0.28)
                    else 10
                )
        pairs = {
            k: self.active[j]
            for j, k in zip(*linear_sum_assignment(edges))
            if edges[j, k] < 1.06
        }
        # If another tagged object occupies an unmatched track's position,
        # close that appearance before a rapid A / B / A return.
        assigned = {id(s) for s in pairs.values()}
        self.active = [
            s
            for s in self.active
            if id(s) in assigned
            or "observed_tag" not in s
            or not any(
                q.get("tag") is not None
                and q["tag"] != s["observed_tag"]
                and _overlap(s["rows"][-1], q) > 0.5
                for q in detections
            )
        ]
        for k, q in enumerate(detections):
            s = pairs.get(k)
            if s is None:
                s = {"rows": []}
                self.segments.append(s)
                self.active.append(s)
            q.update(frame=i, time_s=t, **hints)
            if q.get("tag") is not None:
                s["observed_tag"] = q["tag"]
            s["rows"].append(q)

    def result(self, n):
        kept = []
        proposals = [p for s in self.segments for p in _split_colour_change(s)]
        for s in sorted(proposals, key=lambda p: p["rows"][0]["frame"]):
            rows = s["rows"]
            if (
                rows[0]["time_s"] is not None
                and len(rows) < min(n, 3)
                and not _has_tag(rows)
                and not any(r["score"] > 150 and not r["hand_near"] for r in rows)
            ):
                continue
            s["id"] = f"A{len(kept) + 1:04}"
            s["product"] = f"Product_{len(kept) + 1:03}"
            s["first"], s["last"] = rows[0]["frame"], rows[-1]["frame"]
            s["possible_same"] = []
            for earlier in kept:
                if s["first"] <= earlier["last"]:
                    continue
                if (
                    min(
                        _distance(rows[0], r)
                        for r in earlier["rows"][:: max(1, len(earlier["rows"]) // 8)]
                    )
                    < 0.4
                ):
                    s["possible_same"].append(earlier["id"])
            s["possible_same"] = s["possible_same"][-5:]
            kept.append(s)
        # Reject brief hand-shadow proposals confined to another continuous
        # track. Never suppress isolated short product presentations this way.
        return [
            s
            for s in kept
            if not (
                s["rows"][0]["time_s"] is not None
                and s["rows"][-1]["time_s"] - s["rows"][0]["time_s"] < 0.36
                and not _has_tag(s["rows"])
                and all(r["hand"] > 0.04 for r in s["rows"])
                and any(
                    p["first"] <= s["first"]
                    and p["last"] >= s["last"]
                    and p != s
                    and len(p["rows"]) > len(s["rows"]) * 2
                    for p in kept
                )
            )
        ]


def select(rows, count):
    """Keep coverage across time, then favour unobstructed, distinct views."""

    def score(r):
        return (
            math.log1p(r["sharpness"])
            * math.sqrt(r["score"])
            * (0.43 if r["hand_near"] else 1)
            * (0.35 if r["clipped"] else 1)
        )

    out = []
    for chunk in np.array_split(np.arange(len(rows)), min(count, len(rows))):

        def key(i):
            r = rows[i]
            novelty = min((_distance(r, q) for q in out), default=0)
            return score(r) * (1 + min(novelty, 1))

        out.append(rows[max(chunk, key=key)])
    return out


def consolidate(segments):
    """Bridge simultaneous splits of reflective surfaces during manipulation.

    Evidence must overlap in time, space and colour. An empty interval alone
    can never connect objects. Keep the event for identity review.
    """
    result = []
    flagged = []
    for seg in segments:
        rows = seg["rows"]
        if (
            _has_tag(rows)
            or rows[0]["time_s"] is None
            or min(r["hand"] for r in rows) < 0.01
            and not result
        ):
            result.append(seg)
            continue
        connected = False
        for p in reversed(result):
            if p["last"] < seg["first"] or _has_tag(p["rows"]):
                continue
            prior = {r["frame"]: r for r in p["rows"]}
            common = [r for r in rows if r["frame"] in prior]
            if not common or min(r["hand"] for r in common) < 0.04:
                continue
            interior = p["last"] >= seg["last"]
            if interior and (
                len(common) < 0.5 * len(rows)
                or np.median([r["score"] for r in rows])
                < 0.45 * np.median([r["score"] for r in prior.values()])
            ):
                flagged.append(
                    {
                        "first": seg["first"],
                        "last": seg["last"],
                        "reason": "weak_competing_fragment",
                    }
                )
                connected = True
                break
            if interior or common[-1]["time_s"] - common[0]["time_s"] > 1.6:
                continue
            left = p["rows"][-max(len(common) + 10, 16) :]
            right = rows[: max(len(common) + 10, 16)]
            if not any(
                _overlap(r, q, 0.09) > 0.1
                and np.std(np.array(r["color"]) - q["color"]) < 17
                for r in left
                for q in right
            ):
                continue
            for r in rows:
                if r["frame"] not in prior or prior[r["frame"]]["score"] < r["score"]:
                    prior[r["frame"]] = r
            p["rows"] = [prior[i] for i in sorted(prior)]
            p["last"] = seg["last"]
            p.setdefault("joins", []).append([common[0]["frame"], common[-1]["frame"]])
            connected = True
            break
        if not connected:
            result.append(seg)
    seen = set()
    for index, s in enumerate(result, 1):
        s["product"] = f"Product_{index:03}"
        s["possible_same"] = [i for i in s["possible_same"] if i in seen]
        seen.add(s["id"])
    return result, flagged


def refine(image, row, size):
    """Project the proposal back to the original grid, then follow native edges."""
    h, w = image.shape[:2]
    scale = np.array([w, h]) / size
    poly = (np.asarray(row["polygon"], "f") + 0.5) * scale - 0.5
    x, y, u, v = cv.boundingRect(poly.astype("f"))
    pad = int(max(max(scale) * 8, 0.23 * max(u, v)))
    x, y = max(0, x - pad), max(0, y - pad)
    crop = image[y : y + v + 2 * pad, x : x + u + 2 * pad]
    local = poly - [x, y]
    mask = np.zeros(crop.shape[:2], "uint8")
    cv.fillPoly(mask, [np.rint(local).astype("int32")], 1)
    inner = cv.erode(mask, np.ones((5, 5), "uint8"))
    color = np.array(row["color"])
    # For uniformly coloured parts, use connected, colour-consistent pixels.
    # This avoids growing the true outline by the morphological close radius.
    close = cv.inRange(crop, np.clip(color - 26, 0, 255), np.clip(color + 26, 0, 255))
    chroma = color - color.mean()
    strength = np.linalg.norm(chroma)
    if 24 < strength < 65:
        # Matched chroma rejects leakage from neutral neighbours despite
        # luminance gradients and block noise in the blue/red channels.
        matched = cv.transform(
            crop.astype("f"), (chroma / (chroma @ chroma)).astype("f")[None, :]
        )
        close = (
            (matched > 0.70)
            & (matched < 1.7)
            & (np.abs(crop.mean(2) - color.mean()) < 39)
        ).astype("uint8")
    native = False
    neutral = np.std(color) <= 20
    if inner.any() and np.mean(close[inner > 0] > 0) > 0.74:
        if neutral:
            close = cv.morphologyEx(close, cv.MORPH_OPEN, np.ones((5, 5), "uint8"))
        n, labels, _, _ = cv.connectedComponentsWithStats(close)
        if n < 2:
            return dict(
                row,
                image=image,
                polygon=poly.tolist(),
                native_refined=native,
                bbox=list(cv.boundingRect(poly.astype("f"))),
                pixel_scale=scale.tolist(),
            )
        target = 1 + np.argmax(np.bincount(labels[mask > 0], minlength=n)[1:])
        close = (labels == target).astype("uint8")
        cs = cv.findContours(close, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_NONE)[0]
        if cs:
            c = max(cs, key=cv.contourArea)
            # MJPEG blocks may enlarge the proposal beyond the native region.
            # Keep the eroded colour agreement and overlap checks independent.
            overlap = np.count_nonzero(close & mask)
            if (
                overlap >= 0.70 * mask.sum()
                and overlap >= 0.80 * close.sum()
                and 0.70 * mask.sum() < cv.contourArea(c) < 1.35 * mask.sum()
            ) and not np.any((c <= 0) | (c >= np.array(crop.shape[1::-1]) - 1)):
                native = not neutral
                if neutral:
                    # Keep the raw silhouette unchanged until all four brightness
                    # transitions have been independently located at native size.
                    row = dict(row, gray_candidate=(c[:, 0] + [x, y]).tolist())
                else:
                    local = c[:, 0]
    poly = np.clip(local + [x, y], 0, [w - 1, h - 1])
    return dict(
        row,
        image=image,
        polygon=poly.tolist(),
        native_refined=native,
        bbox=list(cv.boundingRect(poly.astype("f"))),
        pixel_scale=scale.tolist(),
    )


def associate(segments, frames):
    """Check the entire capture before assigning any shared product ID."""
    groups = {}
    blocked = set()
    for s in segments:
        rows = s["rows"]
        tags = {r["tag"] for r in rows if r.get("tag") is not None}
        if len(tags) > 1 or any(r.get("tag_conflict") for r in rows):
            s["identity"] = "tag_collision"
            blocked.update(tags)
            blocked.update(tag for r in rows for tag in r.get("conflicting_tags", []))
        elif tags:
            groups.setdefault(next(iter(tags)), []).append(s)
    for tag, same in groups.items():
        same.sort(key=lambda s: s["first"])
        if tag in blocked or any(a["last"] >= b["first"] for a, b in pairwise(same)):
            for s in same:
                s["identity"] = "tag_collision"
            continue
        product = None
        for s in same:
            support = sum(r.get("tag") == tag for r in s["rows"])
            if support >= min(len(s["rows"]), 3):
                product = product or s["product"]
                s.update(tag=tag, identity="physical_tag", product=product)


def handoff(segments, frames):
    # A brief change of pose can make different parts of the same assembly
    # visible on either side of a detection gap. Flag the join for review.
    out = []
    for s in segments:
        if not out or s["rows"][0]["time_s"] is None:
            out.append(s)
            continue
        prev = out[-1]
        a, b = prev["last"], s["first"]
        if (
            abs(frames[a]["time_s"] - frames[b]["time_s"]) > 0.32
            or any(
                not r["grid"] or r["hand"] <= 0.08
                for r in frames[min(a, b) : max(a, b) + 1]
            )
            or _has_tag(prev["rows"])
            or _has_tag(s["rows"])
        ):
            out.append(s)
            continue
        left = prev["rows"][-12:]
        right = s["rows"][:12]

        def similar(r, q):
            c, d = np.array(r["color"]), np.array(q["color"])
            return (
                np.std(c - d) < 12
                and abs(c.mean() - d.mean()) < 55
                and _overlap(r, q, 0.41) > 0.08
                and r["hand_near"]
                and q["hand_near"]
            )

        if not any(similar(r, q) for r in left for q in right):
            out.append(s)
            continue
        keep = {r["frame"]: r for r in prev["rows"]}
        for r in s["rows"]:
            if r["frame"] not in keep or r["score"] > keep[r["frame"]]["score"]:
                keep[r["frame"]] = r
        prev.update(rows=[keep[i] for i in sorted(keep)], last=max(a, s["last"]))
        prev.setdefault("joins", []).append(sorted([a, b]))
        prev["joins"].extend(s.get("joins", []))
    return out
