"""Separate scale estimates for a printed board and one ruler plane."""

import cv2 as cv
import numpy as np
from eyes10 import check, inside, points, transform


def board_observations(im, settings):
    ar = cv.aruco
    size = settings.get("size", [7, 10])
    pitch, marker = (
        float(settings.get("square_mm", 24)),
        float(settings.get("marker_mm", 16)),
    )
    check(
        len(size) == 2
        and all(type(i) == int and 3 <= i <= 20 for i in size)
        and size[0] * size[1] <= 100
        and 0 < marker < pitch < 1e4,
        "Invalid 4x4_50 board",
    )
    board = ar.CharucoBoard(
        tuple(size), pitch, marker, ar.getPredefinedDictionary(ar.DICT_4X4_50)
    )
    board.setLegacyPattern(settings.get("legacy", False))
    p, ids, _, _ = ar.CharucoDetector(board).detectBoard(im)
    check(ids is not None and len(ids) >= 12, "Need 12+ ChArUco corners")
    ids = ids.ravel()
    uv = p[:, 0].astype(float)
    xy = board.getChessboardCorners()[ids, :2].astype(float)
    hold = np.argsort(ids)[1::4]
    train = np.delete(np.arange(len(ids)), hold)
    return ids, uv, xy, train, hold


def board_map(im, settings):
    ids, uv, xy, train, hold = board_observations(im, settings)
    H, mask = cv.findHomography(xy[train], uv[train], cv.RANSAC, 2.0)
    check(H is not None and mask.mean() >= 0.7, "Inconsistent board corners")
    used = train[mask.ravel() > 0]
    check(
        len(used) >= 6
        and cv.contourArea(cv.convexHull(uv[used].astype("f")))
        > 0.05 * im.shape[0] * im.shape[1],
        "Insufficient board coverage",
    )
    err = np.linalg.norm(transform(xy, H) - uv, axis=1)
    limit = float(settings.get("limit_px", 3))
    failed = bool(err[hold].max() > limit)
    check(
        0 < limit <= 10 and (not failed or settings.get("diagnostic") is True),
        f"Board check failed: {err[hold].max():.2f}px; verify flatness, pose and lens",
    )
    lines = []
    for axis in [0, 1]:
        for level in np.unique(xy[used, axis]):
            group = used[xy[used, axis] == level]
            if len(group) >= 3:
                order = group[np.argsort(xy[group, 1 - axis])]
                lines.append(uv[order].tolist())
    check(len(lines) >= 2, "Need two distributed board lines")
    info = dict(
        mode="charuco",
        failed=failed,
        limit_px=limit,
        lines=lines,
        checks=uv[hold].tolist(),
        used=uv[used].tolist(),
        ids=ids.tolist(),
        pixels=uv.tolist(),
        board_mm=xy.tolist(),
        check_ids=ids[hold].tolist(),
        used_ids=ids[used].tolist(),
        errors_px=err.tolist(),
        check_max_px=float(err[hold].max()),
        H=H.tolist(),
        hull=cv.convexHull(uv[used].astype("f")).tolist(),
    )
    return lambda p, z: transform(p, np.linalg.inv(H)), info


def multiple(im, refs):
    check(2 <= len(refs) <= 64, "Provide 2-64 reference segments on one plane")
    lines = []
    mm = []
    for r in refs:
        pair = points([r["a"], r["b"]], 2, 2)
        inside(pair, im.shape[1], im.shape[0])
        check(
            np.linalg.norm(pair[1] - pair[0]) >= 10 and 0 < float(r["mm"]) < 1e6,
            "Invalid reference",
        )
        lines.append(pair)
        mm.append(float(r["mm"]))
    check(
        len({tuple(sorted(map(tuple, line))) for line in lines}) == len(lines),
        "Repeated reference",
    )
    lengths = np.linalg.norm(np.diff(lines, axis=1)[:, 0], axis=1)
    scales = lengths / mm
    if len(refs) == 2:
        check(
            scales.max() / scales.min() <= 1.015,
            "Two scales disagree; add a third reference",
        )
    good = abs(scales / np.median(scales) - 1) <= 0.015
    check(good.sum() > len(refs) / 2 and good.sum() >= 2, "No scale consensus")
    scale = float(np.average(scales[good], weights=lengths[good] ** 2))
    check(np.max(abs(scales[good] / scale - 1)) <= 0.015, "Excess scale variation")
    return lambda p, z: p / scale, dict(
        mode="references",
        lines=np.array(lines).tolist(),
        accepted=good.tolist(),
        scales=scales.tolist(),
        scale_px_per_mm=scale,
        spread=float(np.std(scales[good]) / scale),
        shortest_px=float(lengths[good].min()),
    )


def draw(page, cal):
    for i, line in enumerate(cal["lines"]):
        ok = "accepted" not in cal or cal["accepted"][i]
        color = (20, 164, 255) if ok else (25, 25, 255)
        pts = np.rint(line).astype("i")
        cv.polylines(page, [pts], False, color, 1, cv.LINE_AA)
        for p in pts:
            cv.circle(page, p, 4, color, 1, cv.LINE_AA)
    for p in cal.get("checks", []):
        cv.drawMarker(
            page, tuple(np.rint(p).astype(int)), (240, 40, 190), cv.MARKER_CROSS, 13, 2
        )
