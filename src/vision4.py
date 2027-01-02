from locations import DATA
from pathlib import Path
import json, time, math, uuid
import numpy as np
import cv2 as cv

ROOT = DATA / "Projects" / "V4"
ROOT.mkdir(parents=True, exist_ok=True)


def output(ext):
    return ROOT / (uuid.uuid4().hex + "." + ext)


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def read(path):
    f = Path(path)
    check(
        f.is_file() and f.suffix.lower() in (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".heic", ".heif"),
        "Image file required.",
    )
    if f.suffix.lower() in (".heic", ".heif"):
        from pillow_heif import open_heif
        from PIL import ImageOps

        # libheif applies irot/imir. Honor any independent EXIF orientation once.
        pil = ImageOps.exif_transpose(open_heif(str(f)).to_pillow()).convert("RGB")
        return cv.cvtColor(np.asarray(pil), cv.COLOR_RGB2BGR)
    im = cv.imdecode(np.fromfile(f, np.uint8), 1)
    check(im is not None, "Cannot decode image.")
    return im


def save(data):
    f = output("json")
    data["report"] = str(f)
    f.write_text(
        json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2), "utf8"
    )
    return data


def profile(path, size):
    data = json.loads(Path(path).read_text("utf-8-sig"))
    K = np.array(data["K"], float)
    d = np.array(data["distortion"], float).ravel()
    check(
        list(size) == data["size"]
        and K.shape == (3, 3)
        and len(d) in (4, 5, 8, 12, 14)
        and np.isfinite(K).all()
        and np.isfinite(d).all()
        and min(K[0, 0], K[1, 1]) > 0,
        "Profile or resolution mismatch.",
    )
    return K, d


def calibration(files, cols=9, rows=6, square_mm=20):
    check(3 <= cols <= 40 and 3 <= rows <= 40 and 0 < square_mm < 1000, "Invalid grid.")
    size = None
    corners = []
    used = []
    skipped = []
    for f in dict.fromkeys(files):
        g = cv.cvtColor(read(f), cv.COLOR_BGR2GRAY)
        if size is None:
            size = g.shape[::-1]
        check(size == g.shape[::-1], "Images must have equal resolution.")
        scale = min(1, 1500 / max(size))
        small = cv.resize(g, None, fx=scale, fy=scale, interpolation=cv.INTER_AREA)
        ok, p = cv.findChessboardCornersSB(
            small, (cols, rows), flags=cv.CALIB_CB_NORMALIZE_IMAGE
        )
        if not ok:
            skipped.append(f)
            continue
        p = cv.cornerSubPix(g, p / scale, (5, 5), (-1, -1), (3, 35, 0.001))
        if any(
            np.mean(np.linalg.norm(p - z, axis=2)) < 0.01 * max(size) for z in corners
        ):
            skipped.append(f)
            continue
        used.append(f)
        corners.append(p)
    check(
        len(used) >= 8,
        "At least eight usable grid views required. Found " + str(len(used)),
    )
    obj = np.zeros((cols * rows, 3), np.float32)
    obj[:, :2] = np.mgrid[0:cols, 0:rows].T.reshape(-1, 2) * square_mm
    while True:
        rms, K, d, rs, ts = cv.calibrateCamera(
            [obj] * len(used), corners, size, None, None, flags=cv.CALIB_FIX_K3
        )
        errors = np.array(
            [
                np.sqrt(
                    np.mean(
                        np.sum((cv.projectPoints(obj, r, t, K, d)[0] - p) ** 2, axis=2)
                    )
                )
                for r, t, p in zip(rs, ts, corners)
            ]
        )
        if len(used) <= 8 or max(errors) < max(0.6, 2 * np.median(errors)):
            break
        j = int(errors.argmax())
        skipped.append(used.pop(j))
        corners.pop(j)
    normals = np.array([cv.Rodrigues(r)[0][:, 2] for r in rs])
    check(
        np.linalg.norm(np.std(normals, axis=0)) > 0.08
        and rms < 1
        and 0.2 * max(size) < K[0, 0] < 8 * max(size),
        "Poor grid coverage or high reprojection error. Retake.",
    )
    return save(
        dict(
            size=list(size),
            K=K.tolist(),
            distortion=d.ravel().tolist(),
            rms_px=rms,
            per_view_px=errors.tolist(),
            used=used,
            skipped=skipped,
            grid=[cols, rows, square_mm],
        )
    )


def region(im, points):
    q = np.array(points, float)
    check(
        q.shape == (2, 2)
        and np.isfinite(q).all()
        and (q >= 0).all()
        and (q < im.shape[1::-1]).all(),
        "Select two opposite corners.",
    )
    x, y = np.rint(q.min(0)).astype(int)
    X, Y = np.rint(q.max(0)).astype(int)
    check(min(X - x, Y - y) >= 14, "Selection too small.")
    return im[y:Y, x:X], np.array([x, y])


def quality(im, points=None):
    a = region(im, points)[0] if points else im
    g = cv.cvtColor(a, cv.COLOR_BGR2GRAY)
    s = min(1, 800 / max(g.shape))
    g = cv.resize(g, None, fx=s, fy=s, interpolation=cv.INTER_AREA)
    sharp = float(cv.Laplacian(g, cv.CV_32F).var())
    dark = float(np.mean(g < 12))
    light = float(np.mean(g > 246))
    tips = []
    if sharp < 45:
        tips.append("Stabilize camera and refocus")
    if dark > 0.32:
        tips.append("Increase diffuse lighting")
    if light > 0.32:
        tips.append("Reduce glare or change light angle")
    if min(a.shape[:2]) < 150:
        tips.append("Move closer for detail")
    if not tips:
        tips.append(
            "Check ruler plane and four anchors. Capture side and bottom views."
        )
    return dict(
        laplacian_var=sharp, dark_fraction=dark, bright_fraction=light, suggestions=tips
    )


def geometry(im, points, kind, ref=None):
    roi, origin = region(im, points)
    g = cv.GaussianBlur(cv.cvtColor(roi, cv.COLOR_BGR2GRAY), (5, 5), 1.2)
    y, x = np.where(cv.Canny(g, 28, 80, L2gradient=True) > 0)
    p = np.column_stack([x, y]).astype(float)
    check(len(p) >= 24, "Insufficient clear edges.")
    rng = np.random.default_rng(310)
    if len(p) > 4500:
        p = p[rng.choice(len(p), 4500, False)]
    h, w = g.shape
    tol = min(3, max(1.5, min(w, h) * 0.008))
    best = 0
    mask = None
    for _ in range(550):
        a, b, c = p[rng.choice(len(p), 3, False)]
        if kind == "line":
            v = b - a
            span = np.linalg.norm(v)
            if span < 8:
                continue
            e = abs((p - a) @ [-v[1], v[0]]) / span
            m = e < tol
            score = m.sum()
        else:
            A = np.array([b - a, c - a])
            if abs(np.linalg.det(A)) < 1:
                continue
            center = a + np.linalg.solve(2 * A, (A * A).sum(1))
            R = np.linalg.norm(center - a)
            if (
                not 0.21 * min(w, h) < R < 0.57 * max(w, h)
                or np.linalg.norm((center - [w / 2, h / 2]) / [w, h]) > 0.24
            ):
                continue
            m = abs(np.linalg.norm(p - center, axis=1) - R) < max(tol, 0.035 * R)
            score = m.sum()
        if score > best:
            best = score
            mask = m
    check(best >= 20, "Insufficient inliers.")
    px, py = p.astype(int).T
    grad = np.column_stack(
        [cv.Sobel(g, cv.CV_32F, 1, 0)[py, px], cv.Sobel(g, cv.CV_32F, 0, 1)[py, px]]
    )
    grad /= np.maximum(np.linalg.norm(grad, axis=1, keepdims=True), 1e-6)
    if kind == "line":
        z = p[mask]
        center = z.mean(0)
        axis = np.linalg.svd(z - center, full_matrices=False)[2][0]
        ends = (
            center
            + np.percentile((z - center) @ axis, [1, 99])[:, None] * axis
            + origin
        )
        check(
            np.mean(abs(grad[mask] @ [-axis[1], axis[0]]) > 0.88) > 0.72
            and len(z) > 0.33 * np.linalg.norm(ends[1] - ends[0]),
            "Inconsistent edge direction.",
        )
        return dict(
            kind=kind,
            segment_px=ends.tolist(),
            inliers=len(z),
            angle_deg=float(np.degrees(np.arctan2(*axis[::-1])) % 180),
        )
    for _ in range(5):
        z = p[mask]
        check(len(z) >= 20, "Too few arc samples.")
        if kind == "circle":
            u, v, t = np.linalg.lstsq(
                np.c_[2 * z, np.ones(len(z))], (z * z).sum(1), rcond=None
            )[0]
            center = np.array([u, v])
            axes = np.repeat(math.sqrt(t + u * u + v * v), 2)
            angle = 0.0
        else:
            cc, dd, angle = cv.fitEllipseAMS(z.astype("float32"))
            center = np.array(cc)
            axes = np.array(dd) / 2
        check(
            axes.min() > 4
            and axes.max() < 0.65 * max(w, h)
            and axes.min() / axes.max() > 0.45,
            "Unstable ellipse. Select tighter bounds.",
        )
        rot = cv.getRotationMatrix2D((0, 0), angle, 1)[:, :2]
        scaled = (p - center) @ rot.T / axes
        err = abs(np.linalg.norm(scaled, axis=1) - 1) * axes.mean()
        mask = err < max(tol, 0.015 * axes.mean())
    normal = (scaled / axes) @ rot
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-8)
    alignment = (normal * grad).sum(1)
    agreement = float(np.mean(abs(alignment[mask]) > 0.86)) if mask.any() else 0.0
    check(
        agreement > 0.72 and mask.sum() > 0.25 * 2 * np.pi * axes.mean(),
        "Inconsistent edge, possibly background or shadow.",
    )
    arc = np.arctan2(*scaled[mask].T[::-1])
    coverage = np.count_nonzero(np.histogram(arc, 24, (-np.pi, np.pi))[0]) / 24
    check(
        coverage >= 0.58 and mask.sum() >= 24,
        "Arc occluded. Face the opening directly and keep it visible.",
    )
    out = dict(
        gradient_agreement=agreement,
        kind=kind,
        center_px=(center + origin).tolist(),
        axes_px=(axes * 2).tolist(),
        angle_deg=angle,
        inliers=int(mask.sum()),
        coverage=coverage,
        rms_px=float(np.sqrt(np.mean(err[mask] ** 2))),
        warnings=[],
    )
    if coverage < 0.85:
        out["warnings"].append("partial_arc")
    if ref and ref["method"] == "plane":
        xy = cv.perspectiveTransform((p[mask] + origin)[None], np.array(ref["H"]))[0]
        check(np.isfinite(xy).all(), "Outside reference plane.")
        if np.any(xy < 0) or np.any(xy > [ref["mm"], ref["height_mm"]]):
            out["warnings"].append("outside_plane")
        out["axes_mm"] = list(cv.fitEllipseAMS(xy.astype("float32"))[1])
    elif ref and ref["method"] != "multi":
        out["axes_mm"] = (2 * axes / ref["px_mm"]).tolist()
        out["warnings"].append("uniform_scale_only")
    else:
        out["warnings"].append("need_planar_reference")
    return out


def fusion(files, label):
    vals = []
    reject = []
    seen = set()
    for f in files:
        s = json.loads(Path(f).read_text("utf-8-sig"))
        key = (s["source"], s["frame"])
        matches = [m for m in s["measurements"] if m["label"] == label]
        if (
            key in seen
            or len(matches) != 1
            or set(matches[0].get("warnings", [])) - {"scale_drift", "only_three_marks"}
        ):
            reject.append(f)
            continue
        val = float(matches[0]["mm"])
        check(np.isfinite(val) and val > 0, "Invalid measurement.")
        vals.append((f, val))
        seen.add(key)
    check(
        len(vals) >= 2,
        "Two independent images required with one matching measurement each, aligned and within anchors.",
    )
    y = np.array([v for f, v in vals])
    med = np.median(y)
    mad = np.median(abs(y - med))
    keep = abs(y - med) <= max(0.05, 0.02 * med, 3.5 * 1.4826 * mad)
    check(keep.sum() >= 2, "Views disagree.")
    delta = float(np.ptp(y[keep]))
    m = float(np.median(y[keep]))
    if np.ptp(y) > max(0.2, 0.05 * m):
        return save(
            dict(
                label=label,
                median_mm=None,
                spread_mm=float(np.ptp(y)),
                review=True,
                samples=vals,
                rejected=reject,
                reason="conflicting_views",
            )
        )
    return save(
        dict(
            label=label,
            median_mm=m,
            spread_mm=delta,
            review=bool(delta > max(0.1, 0.03 * m) or len(y) < 3 or not keep.all()),
            samples=vals,
            used=[f for (f, _), b in zip(vals, keep) if b],
            rejected=reject + [f for (f, _), b in zip(vals, keep) if not b],
        )
    )
