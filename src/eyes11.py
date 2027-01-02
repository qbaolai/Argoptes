"""Agent-side inspection only. No model editing or desktop state changes."""

from video_frames import extract as video_extract
from video_history import state as twin_state
from constraints import probe, network
from solids import solid
from meridian import meridian
from axis_measure import combine as measure_axis
import json, hashlib, uuid
from pathlib import Path
import cv2 as cv
import numpy as np
from scipy.optimize import least_squares
from eyes10 import ROOT, points, check, read, save, profile, quality, transform
from multiview7 import mesh, raster, border, project, View


def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def report(path):
    p = Path(path).resolve()
    check(
        p.parent.parent == ROOT.resolve() and p.name == "evidence.json",
        "Use local eyes report",
    )
    return json.loads(p.read_text("utf8"))


def overlay(out, i, img):
    return save(out, f"map{i}.png", img)


def compare(o, out):
    from revision import review
    versions = o["versions"]
    check(1 <= len(versions) <= 12, "Provide baseline then revisions")
    models = [mesh(p) for p in versions]
    center = (models[0][0].max(0) + models[0][0].min(0)) / 2
    rows = []
    seen = set()
    warnings = []
    for i, v in enumerate(o["views"], 1):
        im = read(v["path"])
        h, w = im.shape[:2]
        sig = hashlib.sha256(im).hexdigest()
        check(sig not in seen, "Duplicate frame")
        seen.add(sig)
        W, H = v.get("canvas", [w, h])
        check(abs(W / H - w / h) < 0.01, "Wrong canvas aspect")
        s = min(1.0, 1400 / max(W, H))
        shape = tuple(np.rint([s * H, s * W]).astype(int))

        def poly(mask, p, k):
            arr = points(p, 3, 2)
            check(((arr >= 0) & (arr <= [W, H])).all(), "Polygon outside canvas")
            cv.fillPoly(mask, [np.rint(arr * s).astype(np.int32)], k)

        truth = np.zeros(shape, np.uint8)
        valid = np.ones(shape, np.uint8)
        poly(truth, v["outline"], 1)
        for hole in v.get("holes", []):
            poly(truth, hole, 0)
        for occ in v.get("ignore", []):
            poly(valid, occ, 0)
        pose = v.get("pose")
        if pose is None:
            check(
                not v.get("holdout"),
                "Holdout requires a fixed pose independent of the outline",
            )
            a = View(dict(v, canvas=[W, H]), models[0][0] - center, size=max(shape))
            pose = a.pose.tolist()
            warnings.append(f"View {i} fitted to baseline, not independent")
            pose[3:6] = (np.asarray(pose[3:6]) / s).tolist()
        P = np.array(pose, float)
        check(
            P.shape == (7,) and np.isfinite(P).all() and P[5] > 0,
            "Pose must be azimuth,elevation,roll,cx,cy,px/unit,inverse_distance",
        )
        valid = cv.erode(valid, np.ones((3, 3), np.uint8))
        valid[[0, -1]] = 0
        valid[:, [0, -1]] = 0

        def edge(m):
            e = border(m) * valid
            check(e.sum() > 5, "Too little contour, check pose and mask")
            return e, cv.distanceTransform(1 - e, cv.DIST_L2, cv.DIST_MASK_PRECISE)

        E, D = edge(truth)
        history = []
        for j, (vertices, faces) in enumerate(models):
            xy = project(vertices - center, P) * s
            check(np.isfinite(xy).all() and np.max(abs(xy)) < 1e7, "Invalid projection")
            m = raster(xy, faces, shape)
            b, d = edge(m)
            err = np.r_[D[b > 0], d[E > 0]] / s
            metrics = dict(
                revision=j,
                iou=float(((m & truth) * valid).sum() / ((m | truth) * valid).sum()),
                mean_px=float(err.mean()),
                p95_px=float(np.percentile(err, 95)),
            )
            worst = np.maximum(b * D, E * d)
            yy, xx = np.unravel_index(np.argmax(worst), shape)
            metrics["peak_canvas"] = [float(xx / s), float(yy / s)]
            metrics["peak_px"] = float(worst[yy, xx] / s)
            metrics["excess_px2"] = float(((m>truth)*valid).sum()/s**2)
            metrics["missing_px2"] = float(((m<truth)*valid).sum()/s**2)
            metrics["offsets_px"] = {}
            feats = {}
            for f in v.get("features", []):
                uv = project(np.array([f["xyz"][j]], float) - center, P)[0]
                check(f["id"] not in feats and np.shape(f["uv"])==(2,) and np.shape(f["xyz"])==(len(models),3),"Check feature IDs and coordinates")
                metrics["offsets_px"][f["id"]] = (uv - f["uv"]).tolist()
                feats[f["id"]] = float(np.linalg.norm(uv - f["uv"]))
            metrics["landmarks_px"] = feats
            if history:
                prev = history[-1]
                metrics["regressed"] = [
                    k for k, x in feats.items() if x > prev["landmarks_px"][k] + 0.01
                ]
                if (
                    metrics["mean_px"] > prev["mean_px"] + 0.01
                    or metrics["iou"] < prev["iou"] - 0.0001
                    or metrics["p95_px"] > prev["p95_px"] + 0.01
                ):
                    metrics["regressed"].append("outline")
            history.append(metrics)
            img = cv.resize(im, shape[::-1], interpolation=cv.INTER_AREA)
            img[valid == 0] //= 4
            for mask, color in [
                ((m > truth) & (valid > 0), (30, 55, 255)),
                ((m < truth) & (valid > 0), (255, 160, 0)),
            ]:
                img[mask] = 0.3 * img[mask] + 0.7 * np.array(color)
            img[E > 0] = 255
            img[b > 0] = (50, 240, 90)
            metrics["map"] = overlay(out, (i - 1) * len(models) + j + 1, img)
        rows.append(
            dict(
                id=i,
                part=v.get("part"),
                holdout=bool(v.get("holdout")),
                pose=pose,
                history=history,
            )
        )
    if not any(r["holdout"] for r in rows):
        warnings.append("No independent view")
    return dict(
        rows=rows,
        center=center.tolist(),
        review=review(rows,o),
        warnings=warnings,
        units="canvas px; red excess, blue missing, white observed, green CAD",
        revisions=[digest(p) for p in versions],
    )


def inspect(o, out):
    tiles = []
    rows = []
    groups = {}
    seen = set()
    for i, v in enumerate(o["views"], 1):
        im = read(v["path"])
        h, w = im.shape[:2]
        sig = hashlib.sha256(im).hexdigest()
        for region in v.get("regions", [dict(id="overview", roi=[[0, 0], [w, h]])]):
            (x, y), (u, z) = np.array(region["roi"], int)
            check(
                0 <= x < u <= w and 0 <= y < z <= h and len(rows) < 48,
                "Invalid crop or >48 tiles",
            )
            a = im[y:z, x:u].copy()
            k = len(rows) + 1
            key = region["id"]
            q = quality(a)
            raw = overlay(out, k, a)
            mode = region.get("mode", "raw")
            if mode in ["red", "green", "blue"]:
                a = cv.cvtColor(
                    a[:, :, ["blue", "green", "red"].index(mode)], cv.COLOR_GRAY2BGR
                )
            elif mode == "clahe":
                lab = cv.cvtColor(a, cv.COLOR_BGR2LAB)
                lab[:, :, 0] = cv.createCLAHE(2, (8, 8)).apply(lab[:, :, 0])
                a = cv.cvtColor(lab, cv.COLOR_LAB2BGR)
            elif mode == "edge":
                a = cv.cvtColor(
                    cv.Canny(cv.cvtColor(a, cv.COLOR_BGR2GRAY), 40, 110),
                    cv.COLOR_GRAY2BGR,
                )
            else:
                check(mode == "raw", "Unsupported filter")
            scale = min(380 / (u - x), 255 / (z - y))
            thumb = cv.resize(
                a, (max(1, round((u - x) * scale)), max(1, round((z - y) * scale)))
            )
            tile = np.full((300, 400, 3), 24, np.uint8)
            th, tw = thumb.shape[:2]
            tile[4 : 4 + th, 10 : 10 + tw] = thumb
            cv.putText(
                tile,
                f"#{k} V{i} {mode}  {x},{y} +{u - x}x{z - y}",
                (8, 284),
                0,
                0.5,
                (210, 240, 240),
                1,
                cv.LINE_AA,
            )
            tiles.append(tile)
            rows.append(
                dict(
                    tile=k,
                    id=key,
                    view=i,
                    mode=mode,
                    raw=raw,
                    quality=q,
                    origin=[int(x), int(y)],
                    native_per_preview_px=[(u - x) / tw, (z - y) / th],
                )
            )
            if region.get("visible", True) and (key, sig) not in seen:
                groups.setdefault(key, []).append((i, v.get("angle"), k))
                seen.add((key, sig))
    check(tiles, "Empty inspection")
    while len(tiles) % 3:
        tiles.append(np.zeros_like(tile))
    sheet = save(
        out,
        "survey.jpg",
        np.vstack([np.hstack(tiles[i : i + 3]) for i in range(0, len(tiles), 3)]),
    )
    plans = {}
    for key in set(o.get("targets", [])) | groups.keys():
        items = groups.get(key, [])
        directions = []
        for i, angle, k in items:
            if angle is None:
                continue
            a, e = np.radians(angle)
            directions.append(
                [np.sin(a) * np.cos(e), -np.cos(a) * np.cos(e), np.sin(e)]
            )
        score = 0
        if len(directions) > 1:
            A = np.asarray(directions)
            score = float(np.degrees(np.arccos(np.clip(abs(A @ A.T).min(), 0, 1))))
        suggestion = None
        if 0 < len(directions) and score < 12:
            az, el = next(r[1] for r in items if r[1] is not None)
            suggestion = (
                [float(az + 35) % 360, float(el)]
                if abs(el) < 55
                else [float(az), float(el - 35 * np.sign(el))]
            )
        plans[key] = dict(
            suggested_az_el=suggestion,
            views=[r[0] for r in items],
            max_ray_angle_deg=score,
            next_action="Expose feature with a coplanar reference"
            if not items
            else "Record view directions or add a 25-45 degree oblique view with shared fiducials"
            if score < 12
            else "Confirm corresponding landmarks and independent scale",
        )
    return dict(sheet=sheet, tiles=rows, coverage=plans)


def unit(v):
    n = np.linalg.norm(v)
    check(n > 1e-9, "Zero axis")
    return v / n


def circle(p):
    m = p.mean(0)
    q = p - m
    check(
        np.linalg.matrix_rank(q) == 2 and np.linalg.cond(q) < 100, "Ill-conditioned arc"
    )
    a = (
        np.linalg.lstsq(2 * q, (q * q).sum(1) - np.mean((q * q).sum(1)), rcond=None)[0]
        + m
    )
    a = least_squares(
        lambda x: np.linalg.norm(p - x, axis=1) - np.linalg.norm(p - x, axis=1).mean(),
        a,
    ).x
    r = np.linalg.norm(p - a, axis=1)
    theta = np.sort(np.arctan2(*(p - a).T[::-1]))
    coverage = 360 - np.degrees(np.diff(np.r_[theta, theta[0] + 2 * np.pi]).max())
    check(coverage >= 30, "Arc too short")
    return a, r.mean(), r.std(), coverage


def gauge(p, k):
    if k == "distance":
        check(len(p) == 2, "Two endpoints")
        return dict(distance_mm=np.linalg.norm(p[1] - p[0]))
    if k in ("gap", "angle"):
        check(len(p) == 4, "Two pairs of endpoints")
        a, b, c, d = p
        u = unit(b - a)
        v = unit(d - c)
        theta = np.degrees(np.arccos(np.clip(abs(u @ v), 0, 1)))
        if k == "angle":
            return dict(acute_deg=theta)
        normal = np.array([-u[1], u[0]])
        check(theta < 5, "Non-parallel edges, use angle")
        return dict(
            gap_mm=abs(((c + d) / 2 - a) @ normal),
            skew_deg=theta,
            taper_mm=abs((d - c) @ normal),
        )
    if k == "pitch":
        check(len(p) >= 3, "Need three or more ordered marks")
        axis = unit(p[-1] - p[0])
        step = np.diff(p @ axis)
        check(min(step) > 0, "Order consecutive marks")
        return dict(
            pitch_mm=step.mean(),
            step_sd_mm=step.std(),
            off_axis_mm=max(abs((p - p[0]) @ [-axis[1], axis[0]])),
        )
    if k == "offset":
        check(len(p) == 2, "Two centers")
        return dict(center_offset_mm=np.linalg.norm(p[0] - p[1]))
    check(k in ("arc", "pcd", "circle") and len(p) >= 3, "Use arc, pcd or circle")
    a, r, e, span = circle(p)
    check(k == "arc" or span > 170, "Insufficient angular coverage")
    result = dict(
        cx_mm=a[0],
        cy_mm=a[1],
        diameter_mm=2 * r,
        radius_mm=r,
        radial_rms_mm=e,
        span_deg=span,
    )
    if k == "pcd":
        t = np.sort(np.arctan2(*(p - a).T[::-1]))
        result["max_spacing_error_deg"] = max(
            abs(np.degrees(np.diff(np.r_[t, t[0] + 2 * np.pi])) - 360 / len(t))
        )
    return result


def metrology(o, out):
    data = report(o["plane_report"])
    r = data["result"]
    src = data["input"]
    check(r["action"] == "plane", "Use a plane report")
    v = src["views"][0]
    check(digest(v["path"]) == r["sources"][0]["sha256_file"], "Image changed")
    coords = r["points_mm"]
    ids = list(coords)
    world = np.array(list(coords.values()))
    pix = transform(world, np.linalg.inv(r["undistorted_to_mm"]))
    anchors = np.array(src["anchors"], float)
    if v.get("camera"):
        check(digest(v["camera"]) == r["sources"][0]["lens_sha256"], "Profile changed")
        im = read(v["path"])
        K, d = profile(v["camera"], im.shape[1::-1])
        anchors[:, :2] = cv.undistortPoints(anchors[:, :2].copy()[:, None], K, d, P=K)[
            :, 0
        ]
    sigma = float(o["sigma_px"])
    scale = float(o.get("scale_sd_fraction", 0))
    check(0 < sigma < 100 and 0 <= scale < 1, "Check noise assumptions")
    rng = np.random.default_rng(11)
    samples = []
    for _ in range(128):
        H, _ = cv.findHomography(
            anchors[:, :2] + rng.normal(0, sigma, anchors[:, :2].shape),
            anchors[:, 2:],
            0,
        )
        if H is not None:
            samples.append(
                transform(pix + rng.normal(0, sigma, pix.shape), H)
                * rng.normal(1, scale)
            )
    check(len(samples) >= 120, "Unstable reference")
    rows = []
    issues = list(r["issues"])
    for g in o["gauges"]:
        ix = [ids.index(i) for i in g["ids"]]
        k = g["kind"]
        val = gauge(world[ix], k)
        sims = []
        for x in samples:
            try:
                sims.append(gauge(x[ix], k))
            except ValueError:
                pass
        check(len(sims) > 100, "Measurement unstable under assumed noise")
        sd = {key: float(np.std([a[key] for a in sims], ddof=1)) for key in val}
        if "diameter_mm" in val and (
            len(ix) == 3 or val["radial_rms_mm"] > src.get("limit_mm", 0.5)
        ):
            issues.append(g["id"] + " insufficient redundancy or high residual")
        rows.append(
            dict(
                id=g["id"], kind=k, value=val, simulated_sd=sd, accepted_draws=len(sims)
            )
        )
    return dict(
        rows=rows,
        issues=issues,
        status="review" if issues else "estimated",
        scope="Conditional spread from independent corrected-pixel noise and shared scale only; excludes lens bias, depth, wrong IDs and systematic errors.",
    )


def cloud(o, out):
    issues = []
    units = "relative"
    if "spatial_report" in o:
        r = report(o["spatial_report"])["result"]
        check(r["action"] == "spatial", "Need spatial report")
        units = "mm"
        issues.extend(r["issues"])
        if r["rejected"]:
            issues.append("Some tracks rejected")
        p = points([r["xyz_mm"][k] for k in o.get("ids", r["xyz_mm"])], 3, 3)
    elif "ply" in o:
        file = Path(o["ply"])
        with file.open("rb") as f:
            check(
                f.readline().strip() == b"ply"
                and f.readline().strip() == b"format ascii 1.0",
                "Need ASCII PLY",
            )
            n = 0
            props = []
            for _ in range(100):
                l = f.readline().decode().strip()
                if l.startswith("element vertex "):
                    n = int(l.split()[-1])
                if l.startswith("property "):
                    props.append(l.split()[-1])
                if l == "end_header":
                    break
            check(
                props[:3] == ["x", "y", "z"]
                and l == "end_header"
                and 3 <= n <= 5000000,
                "Invalid PLY",
            )
            p = points(np.loadtxt(f, max_rows=n, usecols=(0, 1, 2)), 3, 3)
            check(len(p) == n, "Truncated PLY")
        if o.get("units") == "mm":
            units = "mm"
            issues.append("Scale declared by caller")
    else:
        p = points(o["xyz"], 3, 3)
        if o.get("units") == "mm":
            units = "mm"
            issues.append("Scale declared by caller")
    if "box" in o:
        a, b = points(o["box"], 2, 3)
        p = p[((p >= a) & (p <= b)).all(1)]
    check(len(p) >= 3, "Insufficient points")
    kind = o["kind"]
    m = p.mean(0)
    q = p - m
    S, V = np.linalg.eigh(q.T @ q)
    S = np.sqrt(np.maximum(S[::-1], 0))
    V = V.T[::-1]
    check(S[1] > 1e-8, "Collinear points")
    if kind == "section":
        axis = unit(np.asarray(o["normal"], float))
        origin = np.array(o["origin"])
        u = unit(np.cross(axis, np.eye(3)[abs(axis).argmin()]))
        v = np.cross(axis, u)
        cut = (p - origin)[abs((p - origin) @ axis) <= o["half_width"]]
        check(len(cut) > 0, "Empty slice")
        np.savetxt(
            out / "section.csv",
            cut @ np.stack([u, v]).T,
            delimiter=",",
            header="u,v",
            comments="",
        )
        return dict(
            units=units,
            count=len(cut),
            csv=str(out / "section.csv"),
            u=u.tolist(),
            v=v.tolist(),
            issues=issues,
        )
    if kind == "plane":
        normal = V[-1]
        errors = q @ normal
        model = dict(point=m.tolist(), normal=normal.tolist())
        if S[-1] > 0.15 * S[1]:
            issues.append("Weak plane")
    elif kind == "sphere":
        check(len(p) >= 5 and S[-1] > 0.001 * S[0], "Need noncoplanar sphere points")
        a = np.linalg.lstsq(
            2 * q, (q * q).sum(1) - np.mean((q * q).sum(1)), rcond=None
        )[0]
        fit = least_squares(
            lambda x: np.linalg.norm(q - x[:3], axis=1) - x[3],
            np.r_[a, np.linalg.norm(q - a, axis=1).mean()],
            loss="soft_l1",
        )
        check(fit.success, "Sphere fit failed")
        model = dict(center=(fit.x[:3] + m).tolist(), radius=float(fit.x[3]))
        errors = fit.fun
    elif kind == "cylinder":
        check(
            len(p) >= 10 and S[2] > 0.001 * S[0],
            "Need distributed cylinder surface samples",
        )
        fits = []
        if len(q) > 12000:
            q = q[np.random.default_rng(11).choice(len(q), 12000, replace=False)]
            issues.append("Cylinder optimized on 12000 points; residuals on full set")
        for i in range(3):
            z = V[i]
            B = np.delete(V, i, axis=0)

            def decode(x):
                axis = unit(z + x[:2] @ B)
                a = x[2:4] @ B
                return axis, a - axis * (a @ axis)

            def residual(x):
                axis, a = decode(x)
                return np.linalg.norm(np.cross(q - a, axis), axis=1) - x[4]

            init = np.median(np.linalg.norm(q @ B.T, axis=1))
            fit = least_squares(
                residual, [0, 0, 0, 0, init], loss="soft_l1", max_nfev=80
            )
            if fit.success:
                fits.append((fit.cost, decode(fit.x), fit))
        check(fits, "Cylinder fit failed")
        _, (axis, a), fit = min(fits, key=lambda t: t[0])
        errors = np.linalg.norm(np.cross(p - m - a, axis), axis=1) - fit.x[4]
        model = dict(
            axis=axis.tolist(), axis_point=(m + a).tolist(), radius=float(fit.x[4])
        )
        if np.linalg.cond(fit.jac) > 1e5:
            issues.append("Poor cylinder conditioning")
    else:
        raise ValueError("Expected plane, sphere, cylinder or section")
    if "radius" in model and (
        model["radius"] <= 0 or np.percentile(abs(errors), 95) > 0.05 * model["radius"]
    ):
        issues.append(
            "Large radial residual: inspect segmentation and primitive choice"
        )
    return dict(
        model=model,
        units=units,
        n=len(p),
        rms=float(np.sqrt(np.mean(errors**2))),
        p95=float(np.percentile(abs(errors), 95)),
        issues=issues,
    )


def dense(o, out):
    views = o["views"]
    check(len(views) == 2, "Two calibrated images")
    a, b = [read(v["path"]) for v in views]
    check(
        a.shape == b.shape and not np.array_equal(a, b),
        "Use distinct frames with equal resolution",
    )
    h, w = a.shape[:2]
    size = (w, h)
    (K, d), (J, e) = [profile(v["camera"], size) for v in views]
    R = np.asarray(o["R"], float)
    T = np.asarray(o["T_mm"], float)
    check(
        R.shape == (3, 3)
        and np.allclose(R @ R.T, np.eye(3), atol=1e-5)
        and np.linalg.det(R) > 0
        and T.shape == (3,)
        and np.linalg.norm(T) > 0,
        "Invalid calibrated transform",
    )
    A, B, P, Q, F, _, _ = cv.stereoRectify(
        K, d, J, e, size, R, T, flags=cv.CALIB_ZERO_DISPARITY, alpha=0
    )
    check(Q[0, 3] < 0, "Order cameras left to right; horizontal rigs only")

    def rectify(im, K, d, R, P):
        return cv.remap(
            im,
            *cv.initUndistortRectifyMap(K, d, R, P, size, cv.CV_32FC1),
            cv.INTER_LINEAR,
        )

    left = rectify(a, K, d, A, P)
    right = rectify(b, J, e, B, Q)
    g, h2 = [cv.cvtColor(x, cv.COLOR_BGR2GRAY) for x in [left, right]]
    n = int(o.get("disparities", 128))
    check(16 <= n <= min(w // 2, 512) and n % 16 == 0, "Disparities multiple of 16")

    def match(g, h, m):
        s = cv.StereoSGBM_create(
            m,
            n,
            5,
            P1=200,
            P2=800,
            uniquenessRatio=12,
            speckleWindowSize=80,
            speckleRange=2,
            disp12MaxDiff=1,
            mode=cv.STEREO_SGBM_MODE_SGBM_3WAY,
        )
        return s.compute(g, h).astype("f") / 16

    dl = match(g, h2, 0)
    dr = match(h2, g, -n)
    y, x = np.nonzero(dl > 0)
    xr = np.rint(x - dl[y, x]).astype(int)
    keep = (xr >= 0) & (xr < w)
    y, x, xr = y[keep], x[keep], xr[keep]
    ok = (dr[y, xr] >= -n) & (abs(dl[y, x] + dr[y, xr]) <= 1)
    mask = np.zeros_like(g)
    mask[y[ok], x[ok]] = 1
    depth = cv.reprojectImageTo3D(dl, F)
    lo, hi = o["z_mm"]
    check(0 < lo < hi, "Need plausible depth interval")
    good = (
        (mask > 0)
        & np.isfinite(depth).all(2)
        & (depth[:, :, 2] >= lo)
        & (depth[:, :, 2] <= hi)
    )
    if "roi" in views[0]:
        (x1, y1), (x2, y2) = np.asarray(views[0]["roi"], int)
        check(0 <= x1 < x2 <= w and 0 <= y1 < y2 <= h, "Invalid ROI")
        m = np.zeros_like(g)
        m[y1:y2, x1:x2] = 255
        good &= rectify(m, K, d, A, P) == 255
    count = int(good.sum())
    check(count >= 100, "Insufficient consistent disparity")
    preview = cv.applyColorMap(
        np.clip(dl * 255 / n, 0, 255).astype("uint8"), cv.COLORMAP_TURBO
    )
    preview[~good] = 0
    path = out / "dense.ply"
    stride = max(1, int(np.ceil(count / 500000)))
    xyz = depth[good][::stride] @ A
    with path.open("w") as f:
        f.write(
            f"ply\nformat ascii 1.0\nelement vertex {len(xyz)}\nproperty float x\nproperty float y\nproperty float z\nend_header\n"
        )
        np.savetxt(f, xyz, fmt="%.7g")
    return dict(
        ply=str(path),
        count=len(xyz),
        valid_pixels=count,
        overlay=overlay(out, 1, preview),
        frame="Original left camera, mm conditional on supplied calibration. Disparity is not metrology.",
        issues=["Check reflections and background before fitting"],
    )


from measure import measure
from fit2d import fit2d
from bundle import bundle
from cylinder import cylinder
from rangefit import rangefit
from graduations import ruler
from selfcal import selfcal
from handoff import MANAGED, brief, contract, review_page
from hole_pattern import holes


def rig(o, out):
    from rigsolve import rig as run_rig

    return run_rig(o, out)


def cadcheck(o, out):
    from cadcompare import compare_design

    return compare_design(o, out)


def pattern(o, out):
    from cadcompare import pattern as solve

    return solve(o, out)


def stepcal(o, out):
    from stepcal import stepcal as solve

    return solve(o, out)


def video_twin(options):
    from video_twin import analyze
    return analyze(options)


def twin_compare(options):
    from video_compare import compare
    return compare(options)


ACTIONS = {
    "twin_compare": twin_compare,
    "video_twin": video_twin,
    "twin_state": twin_state,
    "rig": rig,
    "holes": holes,
    "cadcheck": cadcheck,
    "stepcal": stepcal,
    "pattern": pattern,
    "measure": measure,
    "fit2d": fit2d,
    "bundle": bundle,
    "cylinder": cylinder,
    "rangefit": rangefit,
    "ruler": ruler,
    "selfcal": selfcal,
    "video": video_extract,
    "axis": measure_axis,
    "probe": probe,
    "network": network,
    "meridian": meridian,
    "solid": solid,
    "audit": compare,
    "inspect": inspect,
    "gauge": metrology,
    "cloud": cloud,
    "dense": dense,
}


def run(action, options):
    if action == "brief":
        return brief(options["receipt"], ROOT)
    if action == "pattern" and "captures" in options:
        batch = options["captures"]
        check(
            isinstance(batch, list)
            and 2 <= len(batch) <= 10
            and "receipts" not in options
            and options.get("same_xy_frame") is True,
            "Supply 2-10 captures in the same coordinate system, or use existing receipts",
        )
        options = {k: v for k, v in options.items() if k != "captures"}
        options["receipts"] = [
            run("holes", {**capture, "brief_only": False})["receipt"]
            for capture in batch
        ]
    short = options.get("brief_only", False)
    check(not short or action in MANAGED, "Brief output unavailable for this action")
    if action == "twin_compare":
        return twin_compare(options)
    if action == "twin_state":
        return twin_state(options)
    if action == "video_twin":
        return video_twin(options)
    if action == "video":
        return video_extract(options)
    if action not in ACTIONS:
        from eyes10 import run as previous

        return previous(action, options)
    out = ROOT / uuid.uuid4().hex
    out.mkdir(parents=True)
    views = options.get("views", [])
    if action in MANAGED and views:
        views = [
            {
                **v,
                **{
                    k: str(Path(v[k]).resolve()) for k in ("path", "camera") if v.get(k)
                },
            }
            for v in views
        ]
        options = {**options, "views": views}
    if action in ("audit", "inspect", "dense"):
        check(1 <= len(views) <= 40, "Provide 1-40 views")
    sources = [v[k] for v in views for k in ("path", "camera") if v.get(k)]
    sources.extend(
        options[k] for k in ("plane_report", "spatial_report", "ply") if k in options
    )
    if action in ("cadcheck", "pattern"):
        check(1 <= len(options["receipts"]) <= 10, "Use 1-10 pinned receipts")
        sources.extend(item["report"] for item in options["receipts"])
    if action in MANAGED:
        # Anchor relative source names to the original execution directory.
        sources = [str(Path(p).resolve()) for p in sources]
        initial = {p: digest(p) for p in sources}
    r = ACTIONS[action](options, out)
    if action in MANAGED:
        check(
            initial == {p: digest(p) for p in sources},
            "Input changed during calculation",
        )
    file = out / "evidence.json"
    r.update(
        version=11,
        action=action,
        report=str(file),
        sha256=initial if action in MANAGED else {p: digest(p) for p in sources},
    )
    if action in MANAGED:
        r.setdefault("output_sha256", {})
        r["agent"] = contract(action, options, r)
        r["review_sha256"] = review_page(out, r)
        r["review_path"] = str(out / "Review.html")
    file.write_text(
        json.dumps(
            dict(input=options, result=r), ensure_ascii=False, allow_nan=False, indent=2
        ),
        "utf8",
    )
    if action in MANAGED:
        r["receipt"] = {"report": str(file), "sha256": digest(file)}
        if short:
            return brief(r["receipt"], ROOT)
    return r
