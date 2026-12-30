from locations import DATA

"""Read-only photo evidence. No desktop state, CAD or network."""
from pathlib import Path
import json, uuid, hashlib, sys
import numpy as np
import cv2 as cv
from scipy.optimize import least_squares
from vision4 import read, profile, quality, check

ROOT = DATA / "Projects" / "Eyes10"


def save(folder, name, im):
    dest = folder / name
    dest.write_bytes(cv.imencode(dest.suffix, im)[1].tobytes())
    return str(dest)


def points(values, n, width):
    x = np.asarray(values, float)
    check(
        x.ndim == 2
        and x.shape[0] >= n
        and x.shape[1] == width
        and np.isfinite(x).all(),
        "Invalid point array",
    )
    return x


def inside(x, w, h):
    check(((x >= 0) & (x < [w, h])).all(), "Point outside original image")


def survey(o, out):
    rows = []
    seen = {}
    tiles = []
    groups = {}
    for i, v in enumerate(o["views"], 1):
        im = read(v["path"])
        h, w = im.shape[:2]
        digest = hashlib.sha256(im).hexdigest()
        roi = v.get("roi")
        if roi:
            a, b = points(roi, 2, 2).astype(int)
            inside(np.array([a, b]), w, h)
            check((b - a >= 10).all(), "ROI must be top left to bottom right")
            crop = im[a[1] : b[1], a[0] : b[0]]
        else:
            crop = im
        q = quality(crop)
        row = dict(
            id=i, size=[w, h], sha256=digest, duplicate_of=seen.get(digest), quality=q
        )
        if digest not in seen:
            seen[digest] = i
            for tag in v.get("visible", []):
                groups.setdefault(tag, []).append(i)
        if roi:
            cv.rectangle(im, tuple(a), tuple(b), (0, 210, 255), max(2, w // 400))
        z = min(384 / w, 270 / h)
        thumb = cv.resize(im, None, fx=z, fy=z, interpolation=cv.INTER_AREA)
        tile = np.full((310, 400, 3), 26, np.uint8)
        y, x = thumb.shape[:2]
        tile[6 : 6 + y, 8 : 8 + x] = thumb
        cv.putText(
            tile,
            f"#{i}   {w}x{h}   " + ("DUPLICATE" if row["duplicate_of"] else ""),
            (10, 298),
            0,
            0.57,
            (255, 231, 148),
            1,
            cv.LINE_AA,
        )
        tiles.append(tile)
        rows.append(row)
    while len(tiles) % 3:
        tiles.append(np.zeros_like(tile))
    sheet = np.vstack([np.hstack(tiles[i : i + 3]) for i in range(0, len(tiles), 3)])
    missing = sorted(set(o.get("targets", [])) - groups.keys())
    return dict(
        sheet=save(out, "survey.jpg", sheet),
        views=rows,
        visible_by_agent=groups,
        missing=missing,
        next_action="Capture missing targets"
        if missing
        else "Verify scale and occlusions in native crops. Visibility is not calibration.",
    )


def frame(v):
    im = read(v["path"])
    h, w = im.shape[:2]
    if v.get("camera"):
        K, d = profile(v["camera"], [w, h])
    else:
        K = d = None

    def correct(x):
        x = points(x, 1, 2)
        inside(x, w, h)
        return (
            cv.undistortPoints(x[:, None, :], K, d, P=K)[:, 0] if K is not None else x
        )

    return im, K, d, correct


def transform(x, H):
    a = np.c_[x, np.ones(len(x))] @ H.T
    check(np.all(abs(a[:, 2]) > 1e-9), "Projection singular")
    return a[:, :2] / a[:, 2, None]


def plane(o, out):
    im, K, d, correct = frame(o["views"][0])
    a = points(o["anchors"], 4, 4)
    p = correct(a[:, :2])
    world = a[:, 2:]
    check(
        len(np.unique(p, axis=0)) == len(p) and len(np.unique(world, axis=0)) == len(p),
        "Repeated anchors",
    )
    for sample in [p, world]:
        m = sample - sample.mean(0)
        check(np.linalg.cond(m) < 200, "Reference anchors nearly collinear")
        norm = m / np.linalg.norm(m, axis=0)
        if len(sample) == 4:
            import itertools

            for triple in itertools.combinations(norm, 3):
                check(
                    abs(np.linalg.det(np.c_[triple, np.ones(3)])) > 1e-5,
                    "Collinear corner triple",
                )
    H, _ = cv.findHomography(p, world, 0)
    check(
        H is not None and np.isfinite(H).all() and np.linalg.matrix_rank(H) == 3,
        "Degenerate anchors",
    )
    hull = cv.convexHull(p.astype("f"))
    check(
        cv.contourArea(hull) > 100
        and (abs(np.c_[p, np.ones(len(p))] @ H[2]) > 1e-7).all(),
        "Small or unstable reference",
    )
    denom = np.c_[p, np.ones(len(p))] @ H[2]
    check(np.all(denom * denom[0] > 0), "Projective horizon crosses anchors")
    errs = np.linalg.norm(transform(p, H) - world, axis=1)
    issues = []
    if K is None:
        issues.append("Uncorrected lens")
    if o.get("coplanar") is not True:
        issues.append("Confirm same physical plane")
    limit = float(o.get("limit_mm", 0.5))
    check(limit > 0 and np.isfinite(limit), "Bad limit")
    if max(errs) > limit:
        issues.append("Anchor residual")
    residual = []
    if o.get("checks"):
        b = points(o["checks"], 1, 4)
        q = correct(b[:, :2])
        check(
            np.min(np.linalg.norm(q[:, None] - p, axis=2)) > 2,
            "Holdout reused for fitting",
        )
        residual = np.linalg.norm(transform(q, H) - b[:, 2:], axis=1).tolist()
        if max(residual) > limit:
            issues.append("Independent check failed")
    else:
        issues.append("Need independent check")
    coords = dict(o.get("points", {}))
    circles = list(o.get("circles", []))
    if o.get("selected"):
        from sensors10 import detect

        crop, rings, lines = detect(
            im, o["views"][0].get("roi"), o["views"][0].get("ignore")
        )
        for tag in o["selected"]:
            check(
                tag[:1] in ("E", "L") and tag[1:].isdigit() and int(tag[1:]) >= 1,
                "Use E1 or L1 etc",
            )
            idx = int(tag[1:]) - 1
            samples = rings[idx]["rim"] if tag[0] == "E" else lines[idx]
            names = [tag + "." + str(i + 1) for i in range(len(samples))]
            check(not set(coords).intersection(names), "Duplicate IDs")
            coords.update(zip(names, samples))
            if tag[0] == "E":
                circles.append(names)
        if o.get("features_verified") is not True:
            issues.append("Inspect overlay for false edges or reflections")
    ids = list(coords)
    x = correct(list(coords.values()))
    xy = transform(x, H)
    o = dict(o, circles=circles)
    for key, pt in zip(ids, x):
        if cv.pointPolygonTest(hull, tuple(pt), False) < 0:
            issues.append("Extrapolation " + key)
    if K is not None:
        im = cv.undistort(im, K, d)
    lo = world.min(0)
    size = np.ptp(world, axis=0)
    scale = min(1800 / max(size), float(o.get("px_mm", 8)))
    check(scale > 0 and min(size) * scale >= 10, "Invalid scale")
    T = np.array(
        [[scale, 0, 32 - lo[0] * scale], [0, scale, 32 - lo[1] * scale], [0, 0, 1]]
    )
    rect = cv.warpPerspective(im, T @ H, tuple(np.ceil(size * scale + 64).astype(int)))
    clean = save(out, "plane.png", rect)
    for label, pt in zip(ids, transform(xy, T)):
        pos = tuple(np.clip(pt, -1e6, 1e6).astype(int))
        cv.circle(rect, pos, 4, (0, 180, 255), 2)
        cv.putText(
            rect,
            label
            if not label.startswith("E") or "." not in label or label.endswith(".1")
            else "",
            pos,
            0,
            0.48,
            (0, 200, 255),
            1,
            cv.LINE_AA,
        )
    dims = dimensions(dict(zip(ids, xy)), o)
    if any(c["radial_rms_mm"] > limit for c in dims["circles"]):
        issues.append("Rim residual exceeds limit")
    return dict(
        status="review" if issues else "checked_plane_only",
        issues=issues,
        anchor_errors_mm=errs.tolist(),
        check_errors_mm=residual,
        undistorted_to_mm=H.tolist(),
        mm_to_rectified=T.tolist(),
        overlay=save(out, "labels.png", rect),
        clean=clean,
        points_mm=dict(zip(ids, xy.tolist())),
        **dims,
    )


def dimensions(x, o):
    lengths = []
    angles = []
    circles = []
    for a, b in o.get("lengths", []):
        lengths.append(dict(ids=[a, b], mm=float(np.linalg.norm(x[a] - x[b]))))
    for a, b, c in o.get("angles", []):
        u = x[a] - x[b]
        v = x[c] - x[b]
        den = np.linalg.norm(u) * np.linalg.norm(v)
        check(den > 1e-8, "Zero angle arm")
        angles.append(
            dict(
                ids=[a, b, c],
                deg=float(np.degrees(np.arccos(np.clip(u @ v / den, -1, 1)))),
            )
        )
    for ids in o.get("circles", []):
        p = points([x[k] for k in ids], 5, 2)
        m = p.mean(0)
        q = p - m
        check(
            len(np.unique(p, axis=0)) >= 5 and np.linalg.cond(q) < 20,
            "Need distributed rim points",
        )
        center = (
            np.linalg.lstsq(
                2 * q, (q * q).sum(1) - np.mean((q * q).sum(1)), rcond=None
            )[0]
            + m
        )
        r = np.linalg.norm(p - center, axis=1)
        theta = np.sort(np.arctan2(*(p - center).T[::-1]))
        check(
            max(np.diff(np.r_[theta, theta[0] + 2 * np.pi])) < np.pi,
            "Insufficient rim coverage",
        )
        circles.append(
            dict(
                ids=ids,
                center_mm=center.tolist(),
                diameter_mm=float(2 * r.mean()),
                radial_rms_mm=float(r.std()),
            )
        )
    return dict(lengths=lengths, angles=angles, circles=circles)


def spatial(o, out):
    tracks = {}
    poses = []
    seen = set()
    issues = []
    threshold = float(o.get("limit_px", 2))
    check(0 < threshold <= 10, "Invalid pixel threshold")
    for i, v in enumerate(o["views"], 1):
        im, K, d, correct = frame(v)
        check(K is not None, "Need matching calibration for each view")
        digest = hashlib.sha256(im).hexdigest()
        check(digest not in seen, "Duplicate image")
        seen.add(digest)
        a = points(v["anchors"], 6, 5)
        p = a[:, :2].copy()
        X = a[:, 2:].copy()
        correct(p)
        check(
            len(np.unique(X, axis=0)) == len(X)
            and np.linalg.matrix_rank(X - X.mean(0)) == 3,
            "Use noncoplanar pose anchors",
        )
        ok, r, t = cv.solvePnP(X, p, K, d)
        check(ok, "Pose failed")
        R = cv.Rodrigues(r)[0]
        C = -R.T @ t[:, 0]

        def err(a):
            check(np.all(a[:, 2:] @ R[2] + t[2, 0] > 0), "Behind camera")
            return np.linalg.norm(
                cv.projectPoints(a[:, 2:].copy(), r, t, K, d)[0][:, 0] - a[:, :2],
                axis=1,
            )

        e = err(a)
        hold = []
        if v.get("checks"):
            b = points(v["checks"], 1, 5)
            correct(b[:, :2])
            check(
                np.min(np.linalg.norm(b[:, None, :2] - p, axis=2)) > 2
                and np.min(np.linalg.norm(b[:, None, 2:] - X, axis=2)) > 1e-6,
                "Reused check",
            )
            hold = err(b).tolist()
        else:
            issues.append(f"View {i}: no independent check")
        check(
            max(e.tolist() + hold) <= threshold,
            f"View {i}: inconsistent pose or holdout",
        )
        poses.append(
            dict(
                id=i,
                center_mm=C.tolist(),
                R=R.tolist(),
                t=t.ravel().tolist(),
                errors_px=e.tolist(),
                checks_px=hold,
            )
        )
        for key, pt in v["points"].items():
            uv = correct([pt])[0]
            ray = R.T @ np.linalg.solve(K, np.r_[uv, 1])
            tracks.setdefault(key, []).append(
                (i, C, ray / np.linalg.norm(ray), K, d, r, t, np.array(pt))
            )
    xyz = {}
    stats = {}
    rejected = {}
    for key, L in tracks.items():
        if len(L) < 2:
            rejected[key] = "Need second view"
            continue
        rays = np.array([a[2] for a in L])
        angle = float(np.degrees(np.arccos(np.clip(np.min(abs(rays @ rays.T)), 0, 1))))
        if angle < 5:
            rejected[key] = "Increase baseline"
            continue
        A = np.eye(3) - rays[:, :, None] * rays[:, None, :]
        init = np.linalg.solve(A.sum(0), sum(M @ v[1] for M, v in zip(A, L)))

        def residual(x):
            return np.concatenate(
                [
                    cv.projectPoints(x.reshape(1, 3), r, t, K, d)[0].ravel() - pt
                    for _, _, _, K, d, r, t, pt in L
                ]
            )

        fit = least_squares(residual, init)
        errors = np.linalg.norm(fit.fun.reshape(-1, 2), axis=1)
        stats[key] = dict(
            view_ids=[a[0] for a in L], angle_deg=angle, errors_px=errors.tolist()
        )
        if (
            not fit.success
            or max(errors) > threshold
            or any((fit.x - a[1]) @ a[2] <= 0 for a in L)
        ):
            rejected[key] = "Check correspondence and camera pose"
            continue
        xyz[key] = fit.x
        stats[key]["worst_axis_mm_per_px"] = float(
            1 / np.linalg.svd(fit.jac, compute_uv=False)[-1]
        )
    for k in ("lengths", "angles"):
        for ids in o.get(k, []):
            if not all(id in xyz for id in ids):
                issues.append("Unavailable " + str(ids))
    dims = {
        k: [ids for ids in o.get(k, []) if all(id in xyz for id in ids)]
        for k in ("lengths", "angles")
    }
    return dict(
        status="review" if issues or rejected or not xyz else "checked_tracks_only",
        issues=issues,
        poses=poses,
        tracks=stats,
        rejected=rejected,
        xyz_mm={k: v.tolist() for k, v in xyz.items()},
        **dimensions(xyz, dims),
    )


def candidates(o, out):
    from sensors10 import detect, markers

    v = o["views"][0]
    im = read(v["path"])
    crop, rings, lines = detect(im, v.get("roi"), v.get("ignore"))
    save(out, "native.png", crop)
    if max(crop.shape) > 1500:
        z = 1500 / max(crop.shape)
        crop = cv.resize(crop, None, fx=z, fy=z, interpolation=cv.INTER_AREA)
    data = dict(ellipses=rings, lines=lines, markers=markers(im))
    file = out / "pixels.json"
    file.write_text(json.dumps(data, allow_nan=False), "utf8")
    return dict(
        overlay=save(out, "labels.png", crop),
        pixels=str(file),
        marker_ids=list(data["markers"]),
        ellipses=[{k: v for k, v in r.items() if k != "rim"} for r in rings],
        lines=lines,
        units="original px; 1-based E/L candidates only, verify against native crop. Not holes or axes by default.",
    )


def run(action, options):
    from sensors10 import board, auto

    actions = {
        "candidates": candidates,
        "target": lambda o, out: board(out),
        "survey": survey,
        "plane": plane,
        "spatial": spatial,
    }
    check(action in actions, "Expected survey, candidates, target, plane or spatial")
    n = 1 if action == "target" else len(options["views"])
    check(
        1 <= n <= 40
        and (action not in ("plane", "candidates") or n == 1)
        and (action != "spatial" or n >= 2),
        "Invalid number of views",
    )
    folder = ROOT / uuid.uuid4().hex
    folder.mkdir(parents=True)
    if action == "plane" and options.get("target"):
        check(
            not options.get("anchors") and not options.get("checks"),
            "Use manual or target anchors, not both",
        )
        options = dict(options, **auto(options["views"][0]))
    result = actions[action](options, folder)
    if "held_marker" in options:
        result["held_marker"] = options["held_marker"]
        if options.get("print_verified") is not True:
            result["issues"].append("Verify horizontal and vertical print scales")
            result["status"] = "review"
    if action not in ("survey", "target"):
        result["sources"] = [
            dict(
                path=v["path"],
                sha256_file=hashlib.sha256(Path(v["path"]).read_bytes()).hexdigest(),
                lens_sha256=hashlib.sha256(Path(v["camera"]).read_bytes()).hexdigest()
                if v.get("camera")
                else None,
            )
            for v in options["views"]
        ]
    result.update(
        report=str(folder / "evidence.json"),
        action=action,
        version=10,
        scope="Observations only. Residuals and local sensitivity are not accuracy guarantees.",
    )
    (folder / "evidence.json").write_text(
        json.dumps(
            dict(input=options, result=result),
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        ),
        "utf8",
    )
    return result
