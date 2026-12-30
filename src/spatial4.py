from vision4 import np, cv, check, profile, read, output, save, Path


def compare(im, path, points, view="front", camera="", xyz=None):
    f = Path(path)
    check(
        f.suffix.lower() == ".stl" and 134 <= f.stat().st_size <= 50000084,
        "Binary STL under 50 MB required.",
    )
    with f.open("rb") as s:
        s.seek(80)
        n = int.from_bytes(s.read(4), "little")
        check(n * 50 + 84 == f.stat().st_size, "Invalid binary STL format.")
        tri = np.fromfile(s, dtype="3f4,(3,3)f4,u2", count=n)["f1"].astype(float)
    v, idx = np.unique(tri.reshape(-1, 3), axis=0, return_inverse=True)
    check(np.isfinite(v).all(), "Invalid STL.")
    pts = np.asarray(points, float)
    check(np.isfinite(pts).all(), "Invalid coordinates.")
    if xyz is not None:
        K, d = profile(camera, im.shape[1::-1])
        obj = np.array(xyz, float)
        check(
            len(pts) >= 6
            and obj.shape == (len(pts), 3)
            and np.linalg.matrix_rank(obj - obj.mean(0)) == 3,
            "At least six noncoplanar 3D–2D pairs required.",
        )
        ok, r, t, inliers = cv.solvePnPRansac(obj, pts, K, d, reprojectionError=3)
        check(ok and len(inliers) >= 6, "No reliable camera pose.")
        r, t = cv.solvePnPRefineLM(
            obj[inliers.ravel()], pts[inliers.ravel()], K, d, r, t
        )
        check(
            ((v @ cv.Rodrigues(r)[0].T + t.ravel())[:, 2] > 0).all(),
            "Model behind camera.",
        )
        xy = cv.projectPoints(v, r, t, K, d)[0][:, 0]
        meta = dict(
            method="perspective",
            rotation=r.tolist(),
            translation=t.tolist(),
            inliers=len(inliers),
        )
    else:
        axes = {"front": (0, 1), "side": (2, 1), "end": (0, 2)}[view]
        a = v[:, axes] * [1, -1]
        check(
            pts.shape == (2, 2) and (pts[1] - pts[0] > 10).all(),
            "Select top-left and bottom-right object bounds.",
        )
        ratios = (pts[1] - pts[0]) / np.ptp(a, axis=0)
        scale = float(ratios.mean())
        xy = (a - (a.min(0) + a.max(0)) / 2) * scale + pts.mean(0)
        meta = dict(
            method="orthographic_bbox",
            view=view,
            px_mm_fitted=scale,
            aspect_mismatch_pct=float(100 * (max(ratios) / min(ratios) - 1)),
            warning="Scale fitted from box. Shape comparison only.",
        )
    h, w = im.shape[:2]
    check((xy >= 0).all() and (xy < [w, h]).all(), "Model outside frame.")
    mask = np.zeros((h, w), np.uint8)
    for face in np.rint(xy).astype("int32")[idx.reshape(-1, 3)]:
        cv.fillConvexPoly(mask, face, 255)
    border = mask - cv.erode(mask, np.ones((3, 3), np.uint8))
    g = cv.GaussianBlur(cv.cvtColor(im, cv.COLOR_BGR2GRAY), (5, 5), 1.2)
    edges = cv.Canny(g, 40, 100)
    check(edges.any() and border.any(), "No edges.")
    dist = cv.distanceTransform(255 - edges, cv.DIST_L2, 5)
    vals = dist[border > 0]
    out = im.copy()
    for sel, col in [(dist <= 3, (60, 230, 60)), (dist > 3, (30, 60, 255))]:
        out[
            cv.dilate(((border > 0) & sel).astype("uint8"), np.ones((3, 3), np.uint8))
            > 0
        ] = col
    png = output("png")
    cv.imencode(".png", out)[1].tofile(png)
    return save(
        dict(
            **meta,
            overlay=str(png),
            median_nearest_edge_px=float(np.median(vals)),
            p90_px=float(np.percentile(vals, 90)),
            within_3px=float(np.mean(vals <= 3)),
            stl=str(path),
            points=points,
        )
    )


def triangulate(a, b, K, baseline):
    check(len(a) >= 20, "Missing correspondences.")
    E, m = cv.findEssentialMat(a, b, K, method=cv.RANSAC, prob=0.999, threshold=1.2)
    check(E is not None and E.shape == (3, 3), "Cannot recover stereo geometry.")
    num, R, t, m = cv.recoverPose(E, a, b, K, mask=m)
    check(
        num >= 18,
        "Too few points in front of both cameras. Translate sideways instead of rotating.",
    )
    valid = m.ravel() > 0
    a = a[valid]
    b = b[valid]
    _, hm = cv.findHomography(a, b, cv.RANSAC, 2.0)
    check(
        hm is None or hm.mean() < 0.95, "Scene nearly planar or viewpoints too similar."
    )
    check(np.isfinite(baseline) and baseline >= 0, "Invalid camera translation.")
    t = t * (baseline or 1.0)
    P = K @ np.eye(3, 4)
    Q = K @ np.c_[R, t]
    X = cv.triangulatePoints(P, Q, a.T.copy(), b.T.copy()).T
    X = X[:, :3] / X[:, 3:]
    second = X @ R.T + t.ravel()

    def project(z):
        p = z @ K.T
        return p[:, :2] / p[:, 2:]

    err = np.maximum(
        np.linalg.norm(project(X) - a, axis=1),
        np.linalg.norm(project(second) - b, axis=1),
    )
    ray = second @ R
    angle = np.degrees(
        np.arccos(
            np.clip(
                (ray * X).sum(1)
                / (np.linalg.norm(ray, axis=1) * np.linalg.norm(X, axis=1)),
                -1,
                1,
            )
        )
    )
    keep = (
        (X[:, 2] > 0)
        & (second[:, 2] > 0)
        & (err < 1.5)
        & (angle > 1.3)
        & np.isfinite(X).all(1)
    )
    check(
        keep.sum() >= 16,
        "Low parallax. Move farther sideways and keep the object stationary.",
    )
    return (
        X[keep],
        a[keep],
        dict(
            count=int(keep.sum()),
            median_error_px=float(np.median(err[keep])),
            median_parallax_deg=float(np.median(angle[keep])),
            units="mm" if baseline else "relative",
            rotation=R.tolist(),
            translation=t.tolist(),
        ),
    )


def stereo(files, camera, baseline_mm=0, boxes=None):
    check(len(files) == 2, "Select exactly two images.")
    detector = cv.SIFT_create(nfeatures=6000)
    allpoints = []
    des = []
    for j, f in enumerate(files):
        im = read(f)
        K, d = profile(camera, im.shape[1::-1])
        im = cv.undistort(im, K, d)
        if j == 0:
            color = im
        g = cv.cvtColor(im, cv.COLOR_BGR2GRAY)
        mask = None
        if boxes:
            mask = np.zeros_like(g)
            cv.rectangle(mask, *np.int32(boxes[j]).tolist(), 255, -1)
        keys, z = detector.detectAndCompute(g, mask)
        check(
            z is not None and len(z) >= 20,
            "Insufficient texture. Select a detailed region.",
        )
        allpoints.append(np.array([q.pt for q in keys]))
        des.append(z)

    def matches(x, y):
        return {
            a.queryIdx: a.trainIdx
            for a, b in cv.BFMatcher().knnMatch(x, y, k=2)
            if a.distance < 0.74 * b.distance
        }

    a = matches(*des)
    b = matches(*des[::-1])
    pairs = [(i, j) for i, j in a.items() if b.get(j) == i]
    check(len(pairs) >= 20, "Insufficient matches. Keep about 70% overlap.")
    i, j = zip(*pairs)
    X, pix, meta = triangulate(
        allpoints[0][list(i)], allpoints[1][list(j)], K, float(baseline_mm)
    )
    x, y = np.rint(pix).astype(int).T
    rgb = color[y, x, ::-1]
    ply = output("ply")
    with ply.open("w") as s:
        s.write(
            "ply\nformat ascii 1.0\nelement vertex %d\nproperty float x\nproperty float y\nproperty float z\nproperty uchar red\nproperty uchar green\nproperty uchar blue\nend_header\n"
            % len(X)
        )
        np.savetxt(s, np.c_[X, rgb], fmt="%.8g %.8g %.8g %d %d %d")
    return save(
        dict(
            **meta,
            files=files,
            camera=camera,
            matches=len(pairs),
            cloud=str(ply),
            baseline_mm=baseline_mm,
        )
    )
