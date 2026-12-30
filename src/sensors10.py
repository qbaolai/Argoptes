"""Native-image candidates and a printable, metrically checkable plane target."""

import numpy as np
import cv2 as cv
from vision4 import check, read

# Black square positions in A4 mm. Keep an unprinted work area.
ORIGINS = [
    (12, 12),
    (93, 12),
    (174, 12),
    (174, 136),
    (174, 261),
    (93, 261),
    (12, 261),
    (12, 136),
]


def board(out):
    ar = cv.aruco
    dic = ar.getPredefinedDictionary(ar.DICT_4X4_50)
    body = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="210mm" height="297mm" viewBox="0 0 210 297"><rect width="210" height="297" fill="white"/>'
    ]
    for i, (x, y) in enumerate(ORIGINS):
        code = ar.generateImageMarker(dic, i, 6)
        for v, u in zip(*np.where(code == 0)):
            body.append(f'<rect x="{x + 4 * u}" y="{y + 4 * v}" width="4" height="4"/>')
    body.append(
        '<path d="M55 48H155M55 46V50M155 46V50M24 158V258M22 158H26M22 258H26" stroke="black" stroke-width=".2"/><g text-anchor="middle" font-size="3" font-family="Arial"><text x="105" y="46">100 mm</text><text x="105" y="252">Argoptes   /   A4   /   100%   /   X,Y = 100 mm</text></g></svg>'
    )
    file = out / "target.svg"
    file.write_text("".join(body), "utf8")
    return dict(
        target=str(file),
        instructions="Print actual size. Check both 100 mm bars and 24 mm markers. Surface must be flush with target, not raised above it.",
    )


def markers(im):
    ar = cv.aruco
    params = ar.DetectorParameters()
    params.cornerRefinementMethod = ar.CORNER_REFINE_SUBPIX
    cs, ids, _ = ar.ArucoDetector(
        ar.getPredefinedDictionary(ar.DICT_4X4_50), params
    ).detectMarkers(im)
    if ids is None:
        return {}
    found = {}
    for idx, c in zip(ids.ravel(), cs):
        i = int(idx)
        if i >= len(ORIGINS):
            continue
        check(i not in found, "Duplicate marker ID")
        found[i] = np.c_[
            c[0], np.array(ORIGINS[i]) + np.array([[0, 0], [24, 0], [24, 24], [0, 24]])
        ].tolist()
    return found


def auto(v):
    m = markers(read(v["path"]))
    check(len(m) >= 4, "Show at least four distinct markers around the face")

    # Withhold a complete marker, leave maximum area for fitting.
    def area(k):
        return cv.contourArea(
            cv.convexHull(np.float32([p[2:] for i in m if i != k for p in m[i]]))
        )

    k = max(sorted(m), key=area)
    check(area(k) > 6500, "Spread markers around work area")
    return dict(
        anchors=[p for i in sorted(m) if i != k for p in m[i]],
        checks=m[k],
        held_marker=k,
    )


def detect(im, roi=None, ignore=None):
    h, w = im.shape[:2]
    (x, y), (u, v) = np.array(roi if roi is not None else [[0, 0], [w, h]], int)
    check(
        0 <= x < u <= w and 0 <= y < v <= h and min(u - x, v - y) > 20,
        "ROI out of bounds",
    )
    crop = im[y:v, x:u].copy()
    gray = cv.cvtColor(crop, cv.COLOR_BGR2GRAY)
    g = cv.GaussianBlur(gray, (5, 5), 1)
    edges = cv.Canny(g, 35, 105, L2gradient=True)
    blocked = np.zeros_like(gray)
    for poly in ignore or []:
        corners = np.asarray(poly, float)
        check(
            corners.ndim == 2
            and corners.shape[0] >= 3
            and corners.shape[1] == 2
            and np.all((corners >= 0) & (corners <= [w, h])),
            "Invalid exclusion polygon",
        )
        cv.fillPoly(blocked, [(corners - [x, y]).astype(np.int32)], 255)
    edges[blocked > 0] = 0
    crop[blocked > 0] //= 3
    curves = cv.findContours(edges, cv.RETR_LIST, cv.CHAIN_APPROX_NONE)[0]
    rings = []
    lines = []
    offset = np.array([x, y])
    for c in sorted(curves, key=len, reverse=True)[:500]:
        if len(c) < 32:
            break
        (a, b), (d, e), theta = cv.fitEllipse(c)
        if min(d, e) < 9 or max(d, e) > max(gray.shape) or min(d, e) / max(d, e) < 0.22:
            continue
        r = np.radians(theta)
        local = (c[:, 0] - [a, b]) @ np.array(
            [[np.cos(r), -np.sin(r)], [np.sin(r), np.cos(r)]]
        )
        z = local / [d / 2, e / 2]
        err = np.abs(np.linalg.norm(z, axis=1) - 1)
        if np.quantile(err, 0.9) > 0.08:
            continue
        bins = (
            np.floor((np.arctan2(z[:, 1], z[:, 0]) + np.pi) * 12 / np.pi).astype(int)
            % 24
        )
        if len(set(bins)) < 22:
            continue
        center = np.array([a, b]) + offset
        if any(
            np.linalg.norm(center - f["center"]) < 2 and abs(f["axes"][1] - e) < 3
            for f in rings
        ):
            continue
        samples = [
            (c[np.flatnonzero(bins == k)[0], 0] + offset).tolist()
            for k in sorted(set(bins))
        ]
        rings.append(
            dict(
                center=center.tolist(),
                axes=[d, e],
                rotation_deg=theta,
                rim=samples,
                p90_fraction=float(np.quantile(err, 0.9)),
            )
        )
        if len(rings) >= 25:
            break
    raw = cv.createLineSegmentDetector().detect(g)[0]
    if raw is not None:
        for a, b in sorted(
            raw.reshape(-1, 2, 2), key=lambda z: -np.linalg.norm(z[0] - z[1])
        )[:25]:
            if np.linalg.norm(a - b) < 18:
                break
            xx, yy = np.linspace(a, b, int(np.linalg.norm(a - b)) + 2).astype(int).T
            if np.any(blocked[yy.clip(0, v - y - 1), xx.clip(0, u - x - 1)]):
                continue
            lines.append((np.array([a, b]) + offset).tolist())
            cv.line(crop, tuple(a.astype(int)), tuple(b.astype(int)), (255, 210, 30), 2)
            cv.putText(
                crop,
                "L" + str(len(lines)),
                tuple(((a + b) / 2).astype(int)),
                0,
                0.55,
                (255, 210, 30),
                2,
            )
    for i, f in enumerate(rings, 1):
        pt = tuple((f["center"] - offset).astype(int))
        cv.ellipse(
            crop,
            pt,
            tuple((np.array(f["axes"]) / 2).astype(int)),
            f["rotation_deg"],
            0,
            360,
            (0, 160, 255),
            2,
        )
        cv.putText(crop, "E" + str(i), pt, 0, 0.55, (0, 160, 255), 2)
    return crop, rings, lines
