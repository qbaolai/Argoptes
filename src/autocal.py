import numpy as np, cv2 as cv, math
from precision import reference, evaluate


def bars(mask):
    rows = []
    for c in cv.findContours(mask, cv.RETR_LIST, cv.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, h = cv.boundingRect(c)
        if max(w, h) < 6 or max(w, h) > max(mask.shape) * 0.32:
            continue
        (a, b), (L, W), theta = cv.minAreaRect(c)
        if W > L:
            L, W, theta = W, L, theta + 90
        if (
            L < 5
            or L < 2.05 * max(1, W)
            or W < 0.75
            or cv.contourArea(c) < 0.47 * W * L
        ):
            continue
        u = np.array([math.cos(math.radians(theta)), math.sin(math.radians(theta))])
        for sign in [1, -1]:
            v = sign * u
            rows.append([a - v[0] * L / 2, b - v[1] * L / 2, *v, L, W])
    return np.array(rows, float)


def groups(B):
    if len(B) < 16:
        return
    ids = np.argsort(-B[:, 4])[:160]
    for i in ids:
        base = B[i, :2]
        v = B[i, 2:4]
        L = B[i, 4]
        d = B[:, :2] - base
        near = np.where(
            ((B[:, 2:4] @ v) > 0.94)
            & (abs(d @ v) < np.linalg.norm(d, axis=1) * 0.38 + L * 0.1)
            & (B[:, 4] > 0.065 * L)
            & (B[:, 4] < 1.7 * L)
            & (B[:, 5] > 0.18 * B[i, 5])
        )[0]
        if len(near) < 12:
            continue
        for j in near[np.argsort(-B[near, 4])[:10]]:
            if j <= i or np.linalg.norm(d[j]) < 1.4 * L or B[j, 4] < 0.63 * L:
                continue
            u = d[j] / np.linalg.norm(d[j])
            n = np.array([-u[1], u[0]])
            subset = near[abs(d[near] @ n) < max(2.1, L * 0.065)]
            if len(subset) < 12:
                continue
            pos = d[subset] @ u
            length = B[subset, 4]
            majors = length > min(L, B[j, 4]) * 0.76
            if majors.sum() < 3:
                continue
            ix = np.argsort(pos[majors])
            m = subset[majors][ix]
            for start in range(len(m) - 2):
                run = m[start : start + 3]
                diff = np.diff(d[run] @ u)
                if min(diff) < max(L * 0.85, 29) or max(diff) > 1.24 * min(diff):
                    continue
                marks = list(run)
                while start + len(marks) < len(m):
                    j2 = m[start + len(marks)]
                    if not 0.82 < ((d[j2] - d[marks[-1]]) @ u) / diff[-1] < 1.22:
                        break
                    diff = np.append(diff, (d[j2] - d[marks[-1]]) @ u)
                    marks.append(j2)
                yield B[marks], B[subset], u


def validate(m, B, u):
    if u[np.argmax(abs(u))] < 0:
        u = -u
        m = m[::-1]
    x = m[:, :2] @ u
    b = B[:, :2] @ u
    lengths = B[:, 4]
    scores = []
    for count in (10, 20):
        if min(np.diff(x)) < 2.7 * count:
            continue
        ratio = []
        middle = []
        cover = []
        dominance = []
        for a, z in zip(x, x[1:]):
            t = (b - a) * count / (z - a)
            gap = abs(t[:, None] - np.arange(1, count))
            g = gap.argmin(0)
            good = gap.min(0) < 0.32
            vals = lengths[g] * good
            cover.append(good.mean())
            half = count // 2 - 1
            short = np.delete(vals, half)
            if not short.any():
                break
            middle.append(vals[half] / np.median(m[:, 4]))
            ratio.append(vals[half] / max(1, np.median(short[short > 0])))
            dominance.append(np.max(short) / np.median(m[:, 4]))
        if len(cover) != len(x) - 1 or len(middle) != len(cover):
            continue
        if (
            min(cover) < 0.48
            or np.mean(cover) < 0.71
            or np.median(ratio) < 1.24
            or not 0.29 < np.median(middle) < 0.94
            or np.median(dominance) > 0.85
        ):
            continue
        scores.append((np.mean(cover) + 0.04 * (count == 20), count))
    if not scores:
        return
    score, count = max(scores)
    n = np.array([-u[1], u[0]])
    slope, offset = np.polyfit(x, m[:, :2] @ n, 1)
    axis = u + n * slope
    axis /= np.linalg.norm(axis)
    normal = np.array([-axis[1], axis[0]])
    base = n * offset
    directions = m[:, 2:4]
    anchor = (
        m[:, :2]
        + directions * ((base - m[:, :2]) @ normal / (directions @ normal))[:, None]
    )
    return (len(m) + score, anchor, m, count, axis, score)


def find(im, box=None):
    full = im
    origin = np.zeros(2)
    if box:
        q = np.array(box)
        if q.shape != (2, 2) or (q < 0).any() or (q >= im.shape[1::-1]).any():
            raise ValueError("Invalid ruler region.")
        origin = q.min(0).astype(int)
        X, Y = q.max(0).astype(int)
        im = im[origin[1] : Y, origin[0] : X]
    if min(im.shape[:2]) < 12:
        raise ValueError("Region too small.")
    scale = min(1, 2100 / max(im.shape))
    small = cv.resize(im, None, fx=scale, fy=scale, interpolation=cv.INTER_AREA)
    gray = cv.cvtColor(small, cv.COLOR_BGR2GRAY)
    candidates = []
    for kind, mask in [
        (
            "gold",
            cv.inRange(
                cv.cvtColor(small, cv.COLOR_BGR2HSV), (10, 40, 95), (43, 255, 255)
            ),
        ),
        (
            "gold",
            cv.inRange(
                cv.cvtColor(small, cv.COLOR_BGR2HSV), (10, 52, 90), (43, 255, 255)
            ),
        ),
        ("dark", cv.inRange(gray, 0, 92)),
        ("light", cv.inRange(gray, 165, 255)),
    ]:
        B = bars(mask)
        seen = set()
        for m, allbars, u in groups(B):
            key = tuple(sorted(map(tuple, m[:, :2].round())))
            if key in seen:
                continue
            seen.add(key)
            result = validate(m, allbars, u)
            if not result:
                continue
            rank, anchor, m, count, axis, score = result
            raw = anchor / scale
            refined = []
            for start, row in zip(raw, m):
                v = row[2:4]
                normal = np.array([-v[1], v[0]])
                width = row[5] / scale
                length = row[4] / scale
                loc = np.linspace(0.16, 0.83, 21)
                steps = np.linspace(-1.15, 1.15, 65) * width
                grid = (
                    start
                    + loc[:, None, None] * length * v
                    + steps[None, :, None] * normal
                )
                patch = cv.remap(
                    im,
                    grid.astype("float32"),
                    None,
                    cv.INTER_LINEAR,
                    borderMode=cv.BORDER_REPLICATE,
                ).astype(float)
                signal = (
                    (patch[:, :, 1] - patch[:, :, 0])
                    if kind == "gold"
                    else patch.mean(2) * (1 if kind == "light" else -1)
                )
                med = []
                for l, z in zip(loc, signal):
                    delta = np.median(z[27:38]) - np.median(z[np.r_[0:8, 57:65]])
                    if delta < 10:
                        continue
                    mid = np.median(z[27:38]) - delta * 0.5
                    indices = np.where(z < mid)[0]
                    left = indices[indices < 32]
                    right = indices[indices > 32]
                    if not len(left) or not len(right):
                        continue
                    i, j = left[-1], right[0]
                    if not 12 < j - i < 47:
                        continue
                    aa = np.interp(mid, z[i : i + 2], steps[i : i + 2])
                    bb = np.interp(
                        mid, z[j - 1 : j + 1][::-1], steps[j - 1 : j + 1][::-1]
                    )
                    med.append((l, (aa + bb) / 2))
                if len(med) >= 10:
                    t, bias = np.polyfit(*np.array(med).T, 1)
                    if abs(bias) < 0.45 * width:
                        start = start + normal * bias
                        row[2:4] = v + normal * t / length
                refined.append(start)
            marks = (np.array(refined) + origin).tolist()
            try:
                r = reference(marks, 10)
            except (ValueError, ZeroDivisionError):
                continue
            ends = (
                (np.array(refined) * scale + m[:, 2:4] * m[:, 4:5]) / scale + origin
            ).tolist()
            candidates.append(
                (
                    rank,
                    dict(
                        kind=kind,
                        marks=marks,
                        ends=ends,
                        intervals_fit=count,
                        axis_deg=float(np.degrees(np.arctan2(*axis[::-1]))),
                        support=float(min(score, 1)),
                        ref=r,
                    ),
                )
            )
        if candidates and kind == "gold":
            break
    if not candidates:
        raise ValueError(
            "Cannot verify three cm marks. Select the full strip or use 4–5 anchors."
        )
    best = max(candidates, key=lambda c: c[0])[1]
    from refine5 import refine

    try:
        refine(im if box is None else full, best)
    except (ValueError, np.linalg.LinAlgError):
        pass
    best["warnings"] = ["verify_cm", "coplanarity_unknown"]
    if len(best["marks"]) == 3:
        best["warnings"].append("only_three_marks")
    if best["ref"]["variation_pct"] > 3:
        best["warnings"].append("scale_drift")
    return best


def metric_plane(z, K):
    p = np.asarray(z["marks"])
    t = np.arange(len(p)) * 10.0
    if len(t) < 4:
        raise ValueError("Camera plane requires at least four cm marks.")
    inv = np.linalg.inv(K)
    ray = lambda q: np.c_[q, np.ones(len(q))] @ inv.T
    A = ray(p)
    B = ray(z["ends"])
    # ray(t) = (origin + t * axis) / (1 + t * axis_z)
    M = np.zeros((len(t), 2, 5))
    M[:, 0, 0] = M[:, 1, 1] = 1
    M[:, 0, 2] = M[:, 1, 3] = t
    M[:, :, 4] = -A[:, :2] * t[:, None]
    v = np.linalg.lstsq(M.reshape(-1, 5), A[:, :2].ravel(), rcond=None)[0]
    U = v[2:]
    length = np.linalg.norm(U)
    U = U / length
    O = np.r_[v[:2], 1.0] / length
    normals = np.cross(A, B)
    normals /= np.linalg.norm(normals, axis=1)[:, None]
    dirs = np.cross(normals, U)
    weights = np.linalg.norm(dirs, axis=1)
    good = weights > 0.11
    if good.sum() < 3:
        raise ValueError("Cannot resolve transverse axis. Use four corners.")
    dirs = dirs[good] / weights[good, None]
    V = np.linalg.svd(dirs * weights[good, None], full_matrices=False)[2][0]
    V -= U * (U @ V)
    V /= np.linalg.norm(V)
    scatter = np.degrees(np.arccos(np.clip(abs(dirs @ V), 0, 1)))
    if max(scatter) > 7 or abs(np.cross(U, V) @ O) / np.linalg.norm(O) < 0.4:
        raise ValueError("Inconsistent tilt. Use four corners.")
    H = np.linalg.inv(K @ np.column_stack((U, V, O)))
    if np.linalg.det(H) < 0:
        H[1] *= -1
    q = cv.perspectiveTransform(p[None], H)[0]
    if np.max(np.abs(q - np.c_[t, np.zeros_like(t)])) > 0.25:
        raise ValueError("Excessive reprojection error.")
    return H, float(max(scatter))


def axial(z):
    r = z["ref"]
    p = np.array(z["marks"])
    u = p[-1] - p[0]
    L = np.linalg.norm(u)
    u /= L
    v = np.array([-u[1], u[0]])
    T = np.array([[*u, -u @ p[0]], [*v, -v @ p[0]], [0, 0, 1.0]])
    a, b, c = r["coeff"]
    return np.array([[a / L, 0, b], [0, 1 / r["px_mm"], 0], [c / L, 0, 1]]) @ T


def rectify(im, H, center, scale):
    h, w = im.shape[:2]
    at = H @ np.r_[center, 1.0]
    if not np.isfinite(at).all() or abs(at[2]) < 1e-10:
        raise ValueError("Unstable projection.")
    corners = np.array([[0, 0, 1], [w, 0, 1], [0, h, 1], [w, h, 1]])
    extent = corners @ H.T
    if np.min(extent[:, 2] / at[2]) < 0.25:
        raise ValueError("Excessive distortion. Retake straight on.")
    q = extent[:, :2] / extent[:, 2:]
    sz = np.ptp(q, axis=0)
    scale = min(scale, 4800 / max(sz))
    T = np.array(
        [
            [scale, 0, 2 - scale * q[:, 0].min()],
            [0, scale, 2 - scale * q[:, 1].min()],
            [0, 0, 1.0],
        ]
    )
    out = cv.warpPerspective(
        im, T @ H, tuple(np.ceil(sz * scale + 4).astype(int)), flags=cv.INTER_CUBIC
    )
    return out, T @ H, scale
