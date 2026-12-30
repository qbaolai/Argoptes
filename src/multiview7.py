"""Image-space comparison with shared cameras and regularised cubic spline cage."""

import numpy as np, json, cv2 as cv
from pathlib import Path
from scipy.optimize import least_squares
from scipy.interpolate import BSpline
from scipy.spatial import cKDTree
from scipy.ndimage import distance_transform_edt


def mesh(path):
    with open(path, "rb") as f:
        f.seek(80)
        n = int.from_bytes(f.read(4), "little")
        if not (0 < n < 1000000 and Path(path).stat().st_size == 84 + n * 50):
            raise ValueError("Expected binary STL")
        tri = np.fromfile(f, dtype="3f4,(3,3)f4,u2", count=n)["f1"]
    v, i = np.unique(tri.reshape(-1, 3), axis=0, return_inverse=True)
    return v.astype(float), i.reshape(-1, 3)


def project(v, p):
    a, e, r = np.deg2rad(p[:3])
    c, s = np.cos(a), np.sin(a)
    axes = np.array(
        [
            [c, s, 0],
            [s * np.sin(e), -c * np.sin(e), -np.cos(e)],
            [s * np.cos(e), -c * np.cos(e), np.sin(e)],
        ]
    )
    z = v @ axes.T
    xy = z[:, :2] @ np.array([[np.cos(r), np.sin(r)], [-np.sin(r), np.cos(r)]])
    return p[3:5] + xy * p[5] / np.maximum(0.2, 1 - z[:, 2:] * p[6])


def border(mask):
    return mask - cv.erode(mask, np.ones((3, 3), np.uint8))


def raster(xy, f, shape):
    mask = np.zeros(shape, np.uint8)
    for t in np.rint(xy).astype(np.int32)[f]:
        cv.fillConvexPoly(mask, t, 1)
    return mask


class View:
    def __init__(self, d, v, size=800):
        self.d = d
        self.k = size / max(d["canvas"])
        w, h = np.rint(np.array(d["canvas"]) * self.k).astype(int)
        self.mask = np.zeros((h, w), np.uint8)
        self.valid = np.ones_like(self.mask)
        poly = np.array(d["outline"]) * self.k
        cv.fillPoly(self.mask, [np.rint(poly).astype(np.int32)], 1)
        for m in d.get("ignore", []):
            cv.fillPoly(self.valid, [np.rint(np.array(m) * self.k).astype(np.int32)], 0)
        self.edge = border(self.mask) * self.valid
        self.span = np.ptp(poly, axis=0).max()
        theta = np.linspace(0, 2 * np.pi, 64, endpoint=False)
        dirs = np.array([np.cos(theta), np.sin(theta)])
        j = np.argmax(poly @ dirs, axis=0)
        x, y = np.rint(poly[j]).astype(int).T
        dirs = dirs[:, self.valid[y, x] > 0]
        if dirs.shape[1] < 16:
            raise ValueError("Insufficient visible boundary")
        target = (poly @ dirs).max(0)
        sample = v[np.unique(np.round(v / 3), axis=0, return_index=True)[1]]
        start = [*d["angle"], 0, 0, 0, 1, 0.0025]
        q = project(sample, start)
        scale = self.span / np.ptp(q, axis=0).max()
        start[3:5] = (poly.max(0) + poly.min(0) - scale * (q.max(0) + q.min(0))) / 2
        start[5] = scale
        bounds = np.array(
            [22, 17, 10, self.span * 0.36, self.span * 0.36, 0.38 * scale, 0.00245]
        )

        def error(p):
            return np.r_[
                ((project(sample, p) @ dirs).max(0) - target) / (0.012 * self.span),
                3 * (p - start) / bounds,
            ]

        self.pose = least_squares(
            error,
            start,
            bounds=(start - bounds, start + bounds),
            loss="soft_l1",
            max_nfev=60,
        ).x

    def render(self, v, f):
        xy = project(v, self.pose)
        return xy, raster(xy, f, self.mask.shape)


def basis(v, lo, hi):
    t = np.clip((v - lo) / (hi - lo), 0, 1)
    B = np.ones((len(v), 1))
    for x, n in zip(t.T, [4, 7, 4]):
        knots = np.r_[np.zeros(3), np.linspace(0, 1, n - 2), np.ones(3)]
        A = BSpline(knots, np.eye(n), 3)(x)
        B = (B[:, :, None] * A[:, None, :]).reshape(len(x), -1)
    return B


def warp(v, params):
    lo, hi, C = map(np.array, params)
    return v + basis(v, lo, hi) @ C


def refine(v, f, views, iterations=3):
    lo = v.min(0)
    hi = v.max(0)
    C = np.zeros((112, 3))
    B = basis(v, lo, hi)
    for _ in range(iterations):
        vv = v + B @ C
        mat = []
        rhs = []
        for a in views:
            if a.d.get("holdout"):
                continue
            xy, mask = a.render(vv, f)
            edge = border(mask) * cv.erode(a.valid, np.ones((9, 9), np.uint8))
            rim = np.argwhere(edge)[:, ::-1][::4]
            if not len(rim):
                continue
            dist, i = cKDTree(xy).query(rim)
            i = np.unique(i[dist < 2])
            truth = np.argwhere(a.edge)[:, ::-1]
            err, j = cKDTree(truth).query(xy[i])
            delta = truth[j] - xy[i]
            weight = np.minimum(1, 0.026 * a.span / (err + 0.01))[:, None]
            J = np.stack(
                [
                    (project(vv[i] + axis * 0.01, a.pose) - xy[i]) / 0.01
                    for axis in np.eye(3)
                ],
                axis=2,
            )
            mat.append(
                (
                    B[i, None, :, None]
                    * J[:, :, None, :]
                    * weight[:, None, :, None]
                    / a.pose[5]
                ).reshape(-1, 336)
            )
            rhs.append((delta * weight / a.pose[5]).ravel())
        A = np.vstack(mat)
        y = np.concatenate(rhs)
        C += 0.85 * np.linalg.solve(
            A.T @ A + 1.2 * np.eye(336), A.T @ y - 1.2 * C.ravel()
        ).reshape(-1, 3)
        C = np.clip(C, -5, 5)
    return [lo.tolist(), hi.tolist(), C.tolist()]


def scores(a, mask):
    valid = a.valid.astype(bool)
    truth = a.mask.astype(bool)
    p = mask.astype(bool)
    iou = ((p & truth) & valid).sum() / ((p | truth) & valid).sum()
    b = border(mask) * a.valid
    distances = np.r_[
        distance_transform_edt(1 - a.edge)[b > 0],
        distance_transform_edt(1 - b)[a.edge > 0],
    ]
    return [round(100 * iou, 3), round(100 * np.mean(distances) / a.span, 3)]


def compare(old, new, spec, folder):
    out = Path(folder)
    out.mkdir(exist_ok=True, parents=True)
    v, f = mesh(old)
    u, g = mesh(new)
    rows = []
    center = (v.max(0) + v.min(0)) / 2
    for i, d in enumerate(spec, 1):
        a = View(d, v - center)
        img = cv.resize(
            cv.imdecode(np.fromfile(d["path"], np.uint8), 1),
            a.mask.shape[::-1],
            interpolation=cv.INTER_AREA,
        )
        img[a.valid == 0] //= 3
        masks = [a.render(v - center, f)[1], a.render(u - center, g)[1]]
        for b, color in zip(
            [a.mask, *masks], [(255, 255, 255), (20, 120, 255), (80, 255, 30)]
        ):
            img[cv.dilate(border(b) * a.valid, np.ones((2, 2), np.uint8)) > 0] = color
        cv.imencode(".jpg", img)[1].tofile(out / f"{i:02}.jpg")
        rows.append(
            dict(
                id=i,
                holdout=d.get("holdout", False),
                old=scores(a, masks[0]),
                new=scores(a, masks[1]),
                pose=a.pose.tolist(),
            )
        )
    report = dict(
        metrics=["visible_IoU_pct", "symmetric_edge_error_pct_span"],
        center=center.tolist(),
        rows=rows,
    )
    (out / "scores.json").write_text(json.dumps(report, indent=2))
    return report


def tracks(views, center):
    # Mutual ratio test within visible object masks, reject ill-conditioned 3D fits.
    sift = cv.SIFT_create(contrastThreshold=0.018)
    feats = []
    out = []
    for a in views:
        gray = cv.imdecode(np.fromfile(a.d["path"], np.uint8), 0)
        gray = cv.resize(gray, a.mask.shape[::-1], interpolation=cv.INTER_AREA)
        kp, des = sift.detectAndCompute(
            cv.createCLAHE(2, (8, 8)).apply(gray),
            cv.erode(a.mask * a.valid, np.ones((11, 11), np.uint8)) * 255,
        )
        feats.append((np.array([k.pt for k in kp]), des))

    def matches(x, y):
        return {
            (m.queryIdx, m.trainIdx)
            for m, n in cv.BFMatcher().knnMatch(x, y, k=2)
            if m.distance < 0.72 * n.distance
        }

    for i, (x, X) in enumerate(feats):
        if X is None or len(X) < 2:
            continue
        for j, (y, Y) in enumerate(feats[:i]):
            if Y is None or len(Y) < 2:
                continue
            a, b = views[i], views[j]
            back = matches(Y, X)
            for u, v in sorted(matches(X, Y)):
                if (v, u) not in back:
                    continue

                def err(p):
                    return np.r_[
                        project(p[None], a.pose)[0] - x[u],
                        project(p[None], b.pose)[0] - y[v],
                    ]

                fit = least_squares(err, np.zeros(3), max_nfev=16)
                if np.linalg.norm(fit.fun) > 3 or np.linalg.cond(fit.jac) > 12:
                    continue
                if any(np.abs(fit.x) > a.half * 1.08):
                    continue
                out.append(
                    dict(
                        pair=[a.index, b.index],
                        xyz=(fit.x + center).tolist(),
                        residual_px=float(np.linalg.norm(fit.fun)),
                    )
                )
    return out


def reconstruct(old, spec, folder, new=None):
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    v, f = mesh(old)
    center = (v.max(0) + v.min(0)) / 2
    train = []
    seen = set()
    import hashlib

    for i, d in enumerate(spec, 1):
        digest = hashlib.sha256(Path(d["path"]).read_bytes()).digest()
        if digest in seen:
            raise ValueError("Duplicate frame")
        seen.add(digest)
        if d.get("holdout"):
            continue
        a = View(d, v - center)
        a.index = i
        a.half = np.ptp(v, axis=0) / 2
        train.append(a)
    if len(train) < 2:
        raise ValueError("Need multiple training views")
    step = np.ptp(v, axis=0).max() / 155
    pts = np.stack(
        np.meshgrid(*[np.arange(-r, r, step) for r in train[0].half]), -1
    ).reshape(-1, 3)
    votes = np.zeros(len(pts), int)
    for a in train:
        x, y = np.rint(project(pts, a.pose)).astype(int).T
        h, w = a.mask.shape
        keep = (x >= 0) & (x < w) & (y >= 0) & (y < h)
        x = x[keep]
        y = y[keep]
        votes[keep] += a.valid[y, x]
        keep[keep] = (cv.dilate(a.mask, np.ones((7, 7), np.uint8))[y, x] > 0) | (
            a.valid[y, x] == 0
        )
        pts = pts[keep]
        votes = votes[keep]
    hull = pts[votes >= 2] + center
    np.save(out / "visual_hull.npy", hull)
    candidates = tracks(train, center)
    (out / "tracks.json").write_text(json.dumps(candidates))
    if new is None:
        _, idx, inv = np.unique(
            np.round(v / step), axis=0, return_index=True, return_inverse=True
        )
        g = inv.ravel()[f]
        g = g[(g[:, 0] != g[:, 1]) & (g[:, 1] != g[:, 2]) & (g[:, 0] != g[:, 2])]
        params = refine(v[idx] - center, g, train, 5)
        params[:2] = (np.array(params[:2]) + center).tolist()
        (out / "warp.json").write_text(json.dumps(params))
        # Preserve triangle order in binary STL without loading desktop mesh dependencies
        new = out / "candidate.stl"
        tri = warp(v, params)[f]
        data = np.zeros(len(f), dtype="3f4,(3,3)f4,u2")
        normals = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        data["f0"] = normals / np.maximum(
            np.linalg.norm(normals, axis=1, keepdims=True), 1e-12
        )
        data["f1"] = tri
        with new.open("wb") as stream:
            stream.write(bytes(80) + len(f).to_bytes(4, "little"))
            data.tofile(stream)
    result = compare(old, new, spec, out)
    for row in result["rows"]:
        p = row["pose"]
        row["effective_focal_canvas_px"] = (
            p[5] / p[6] * max(spec[row["id"] - 1]["canvas"]) / 800
        )
        row["review"] = bool(
            row["new"][0] < row["old"][0] or row["new"][1] > row["old"][1]
        )
    result.update(
        folder=str(out),
        candidate=str(new),
        tentative_matches=len(candidates),
        hull_samples=len(hull),
        warning="Model-conditioned cameras, approximate hull, tentative tracks. No independent metric depth. Inspect overlays and rigid parts.",
    )
    (out / "scores.json").write_text(json.dumps(result, indent=2))
    return result
