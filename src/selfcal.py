"""Metric planar self-calibration with shared rigid geometry in board coordinates."""

import hashlib

import cv2 as cv
import numpy as np
from scipy.optimize import least_squares

from eyes10 import check, inside, points, read, save
from multiscale import board_observations, draw
from rangefit import hashes, label, matrix


def anchors(im, v):
    h, w = im.shape[:2]
    if "charuco" in v:
        _, uv, xy, train_ids, check_ids = board_observations(im, v["charuco"])
        rows = np.column_stack((uv, xy))
        train, test = rows[train_ids], rows[check_ids]
        lines = []
        for axis in (0, 1):
            for level in np.unique(train[:, axis + 2]):
                group = train[train[:, axis + 2] == level]
                if len(group) >= 3:
                    lines.append(group[group[:, 3 - axis].argsort(), :2])
        draw(im, {"lines": lines})
    elif "stations" in v:
        width = float(v["width_mm"])
        q = points(v["stations"], 4, 5)
        check(0 < width < 1e4 and len(set(q[:, 4])) == len(q), "Invalid ruler stations")
        q = q[q[:, 4].argsort()]
        rows = np.stack(
            [
                np.column_stack((q[:, i : i + 2], q[:, 4], np.full(len(q), y)))
                for i, y in [(0, 0), (2, width)]
            ],
            axis=1,
        )
        hold = np.arange(len(q)) % 4 == 1
        train, test = [rows[m].reshape(-1, 4) for m in (~hold, hold)]
        draw(im, {"lines": [*rows[:, :, :2], *rows[:, :, :2].transpose(1, 0, 2)]})
    else:
        train, test = points(v["anchors"], 6, 4), points(v["checks"], 2, 4)
    both = np.vstack((train, test))
    inside(both[:, :2], w, h)
    for part in (both[:, :2], both[:, 2:]):
        check(len(np.unique(part, axis=0)) == len(part), "Duplicate control or check")
    check(
        np.linalg.matrix_rank(train[:, 2:] - train[:, 2:].mean(0)) == 2,
        "Need noncollinear controls",
    )
    return train, test


def geometry(kind, x):
    if kind == "barrel":
        theta, offset, log_r = x
        return np.array(
            [[-offset * np.sin(theta), offset * np.cos(theta), -np.exp(log_r)]]
        )
    a, b = x[:2]
    dims = np.exp(x[2:5] if kind == "box" else x[2:])
    if kind == "box":
        l, w, h = dims
        c, s = np.cos(x[5]), np.sin(x[5])
        base = np.array([[0, 0], [l, 0], [l, w], [0, w]]) @ np.array(
            [[c, s], [-s, c]]
        ) + [a, b]
        return np.column_stack((np.vstack((base, base)), np.repeat([0, -h], 4)))
    if kind == "cone":
        return np.array([[a, b, -dims[1]]])
    if kind == "sphere":
        return np.array([[a, b, -dims[0]]])
    return np.empty((0, 3))


def rules(P, constraints):
    result = []

    def unit(v):
        check(np.linalg.norm(v) > 1e-8, "Zero-length constraint")
        return v / np.linalg.norm(v)

    for rule in constraints:
        kind = rule["kind"]
        a, b, c, d = [P[i] for i in rule["ids"]]
        sigma = float(rule["sigma"])
        check(0 < sigma < 1e5, "Invalid constraint sigma")
        if kind == "parallel":
            e = np.cross(unit(b - a), unit(d - c))
        elif kind == "perpendicular":
            e = np.dot(unit(b - a), unit(d - c))
        elif kind == "concentric":
            e = (a + b - c - d) / 2
        elif kind == "symmetry":
            n = unit(d - c)
            e = a - 2 * np.dot(a - c, n) * n - b
        else:
            raise ValueError("Unknown constraint")
        result.extend(np.atleast_1d(e / sigma))
    return result


def selfcal(o, out):
    views = o["views"]
    check(
        1 <= len(views) <= 16 and o.get("shared_camera") is True,
        "Confirm shared camera settings",
    )
    shape = o.get("shape", {})
    kind = shape.get("kind", "none")
    n = {"box": 3, "sphere": 1, "cone": 2, "barrel": 1, "none": 0}[kind]
    initial = []
    if n:
        dims = np.asarray(shape["dimensions_mm"], float)
        check(
            dims.shape == (n,) and np.all((dims > 0) & (dims < 1e5)),
            "Invalid starting dimensions",
        )
        initial = [*points([shape["origin_mm"]], 1, 2)[0], *np.log(dims)]
        if kind == "barrel":
            theta = float(shape.get("yaw_rad", 0))
            initial[:2] = [
                theta,
                initial[1] * np.cos(theta) - initial[0] * np.sin(theta),
            ]
        if kind == "box":
            initial.append(float(shape.get("yaw_rad", 0)))
    tracks = o.get("landmarks", {})
    keys = list(tracks)
    check(
        len(keys) <= 60
        and all(sum(k in v.get("points", {}) for v in views) >= 2 for k in keys),
        "Need multiple views per track",
    )
    data = []
    equations = []
    seen = set()
    for v in views:
        im = read(v["path"])
        h, w = im.shape[:2]

        key = hashlib.sha256(im.tobytes()).digest()
        check(key not in seen, "Repeated image")
        seen.add(key)
        if data:
            check(
                im.shape == data[0][0].shape,
                "Use identical image dimensions and orientation",
            )
        train, test = anchors(im, v)
        L = max(w, h)
        H, _ = cv.findHomography(
            train[:, 2:], (train[:, :2] - [(w - 1) / 2, (h - 1) / 2]) / L
        )
        check(H is not None, "Invalid plane")
        a, b = H[:, :2].T
        equations.extend(
            [
                [a[2] * b[2], -a[:2] @ b[:2]],
                [a[2] ** 2 - b[2] ** 2, b[:2] @ b[:2] - a[:2] @ a[:2]],
            ]
        )
        obs = (
            points(
                v["object"], {"box": 8, "sphere": 6, "cone": 6, "barrel": 6}[kind], 2
            )
            if n
            else np.empty((0, 2))
        )
        check(kind != "box" or len(obs) == 8, "Need eight corners")
        inside(obs, w, h)
        for k, p in v.get("points", {}).items():
            check(k in tracks, "Unknown landmark")
            inside(points([p], 1, 2), w, h)
        data.append((im, train, test, obs, v.get("points", {})))
    A, B = np.array(equations).T
    f = (
        L * np.sqrt(np.clip(A @ B / max(A @ A, 1e-30), 0.09, 16))
        if np.linalg.norm(A) > 1e-12
        else L
    )
    K = matrix(w, h, f)
    x0 = [np.log(f)]

    height = float(o.get("reference_height_mm", 0))
    check(0 <= height < 1e4, "Invalid plane elevation")

    def plane(q):
        return np.column_stack((q[:, 2:], np.full(len(q), -height)))

    for _, q, *_ in data:
        ok, r, t = cv.solvePnP(plane(q), np.ascontiguousarray(q[:, :2]), K, None)
        check(ok, "Pose initialization failed")
        x0.extend([*r.ravel(), *t.ravel()])
    radial = o.get("radial") is True
    if radial:
        x0.append(0.0)
    start = len(x0)
    x0.extend(initial)
    offset = len(x0)
    if keys:
        x0.extend(points(list(tracks.values()), 1, 3).ravel())
    reports = []

    def residual(x, report=False):
        f = np.exp(x[0])
        K = matrix(w, h, f)
        distortion = np.array([x[start - 1], 0, 0, 0, 0]) if radial else None
        X = geometry(kind, x[start:offset]) if n else np.empty((0, 3))
        P = dict(zip(keys, x[offset:].reshape(-1, 3)))
        err = rules(P, o.get("constraints", []))
        for i, (im, q, test, obs, marks) in enumerate(data):
            r = x[1 + 6 * i : 4 + 6 * i]
            t = x[4 + 6 * i : 7 + 6 * i]
            R = cv.Rodrigues(r)[0]
            C = -R.T @ t

            def project(Y, r=r, t=t):
                return cv.projectPoints(Y, r, t, K, distortion)[0][:, 0]

            pred = project(plane(q))
            local = list((pred - q[:, :2]).ravel())
            for k, p in marks.items():
                local.extend(project(P[k][None])[0] - p)
            if kind == "box":
                local.extend((project(X) - obs).ravel())
            elif n:
                radius = np.exp(x[start + 2])
                uv = cv.undistortPoints(obs, K, distortion, P=K)[:, 0]
                rays = np.column_stack((uv - K[:2, 2], np.full(len(obs), f))) @ R
                if kind == "barrel":
                    theta = x[start]
                    axis = np.array([np.cos(theta), np.sin(theta), 0.0])
                    normals = np.cross(rays, axis)
                    norms = np.linalg.norm(normals, axis=1)
                    signed = normals @ (X[0] - C) / np.maximum(norms, 1e-10)
                    if report:
                        check(
                            signed.min() < 0 < signed.max(),
                            "Sample both sides of barrel",
                        )
                    local.extend(
                        (abs(signed) - radius)
                        * f
                        / np.linalg.norm(np.cross(X[0] - C, axis))
                    )
                elif kind == "sphere":
                    rays /= np.linalg.norm(rays, axis=1)[:, None]
                    distance = np.linalg.norm(np.cross(rays, X[0] - C), axis=1)
                    local.extend((distance - radius) * f / np.linalg.norm(X[0] - C))
                else:
                    local.extend(project(X)[0] - obs[0])
                    scale = -C[2] / rays[1:, 2]
                    rim = C + rays[1:] * scale[:, None]
                    local.extend(
                        (np.linalg.norm(rim[:, :2] - X[0, :2], axis=1) - radius) / scale
                    )
            err.extend(local)
            if report:
                check(
                    C[2] < 0
                    and np.all(
                        np.vstack([plane(q), plane(test), X, *P.values()]) @ R[2] + t[2]
                        > 0
                    ),
                    "Invalid cheirality",
                )
                delta = np.linalg.norm(project(plane(test)) - test[:, :2], axis=1)
                for group, color in [
                    (q[:, :2], (0, 160, 255)),
                    (test[:, :2], (30, 230, 50)),
                    (obs, (255, 255, 0)),
                    (list(marks.values()), (255, 0, 255)),
                ]:
                    for p in group:
                        cv.circle(im, tuple(np.rint(p).astype(int)), 5, color, 2)
                for p in np.vstack(
                    [pred, project(plane(test)), *([project(X)] if n else [])]
                ):
                    cv.drawMarker(
                        im,
                        tuple(np.rint(p).astype(int)),
                        (0, 0, 255),
                        cv.MARKER_CROSS,
                        10,
                    )
                reports.append(
                    {
                        "center_mm": C.tolist(),
                        "R": R.tolist(),
                        "support_mm": float(-C[2]),
                        "check_max_px": float(delta.max()),
                        "rms_px": float(np.sqrt(np.mean(np.square(local)))),
                        "controls": q.tolist(),
                        "checks": test.tolist(),
                    }
                )
        return np.array(err)

    lower = np.full(len(x0), -np.inf)
    upper = -lower
    if radial:
        lower[start - 1], upper[start - 1] = -0.5, 0.5
    lower[0], upper[0] = np.log([L * 0.1, L * 10])
    lower[start + 2 : start + 2 + n], upper[start + 2 : start + 2 + n] = (
        np.log(0.001),
        np.log(1e5),
    )
    fit = least_squares(
        residual, x0, bounds=(lower, upper), x_scale="jac", loss="soft_l1", max_nfev=200
    )
    x = fit.x
    residual(x, True)
    J = fit.jac
    # Eliminate nuisance parameters before evaluating log-focal information.
    j = J[:, 0]
    info = np.linalg.norm(j - J[:, 1:] @ np.linalg.lstsq(J[:, 1:], j, rcond=None)[0])
    sigma = max(1, np.sqrt(np.mean(fit.fun**2))) / max(info, 1e-12)
    issues = []
    if n and np.linalg.matrix_rank(J) == len(x):
        uncertainty = np.linalg.norm(
            np.linalg.pinv(J)[start + 2 : start + 2 + n], axis=1
        ) * max(1, np.sqrt(np.mean(fit.fun**2)))
        if max(uncertainty) > 0.15:
            issues.append("Weak shape dimensions")
    if radial and 1 + 3 * x[start - 1] * (w * w + h * h) / (4 * np.exp(2 * x[0])) < 0.2:
        issues.append("Unstable radial distortion")

    if (
        not fit.success
        or np.any(fit.active_mask)
        or sigma > 0.15
        or np.linalg.matrix_rank(J) < len(x)
    ):
        issues.append("Weak geometry or unstable solution")
    if (
        any(r["check_max_px"] > 3 or r["rms_px"] > 2 for r in reports)
        or np.max(abs(fit.fun)) > 6
    ):
        issues.append("Excessive residuals or held-out error")
    solution = None
    dims = np.exp(x[start + 2 : start + 2 + n]).tolist()
    if not issues:
        solution = {
            "focal_px": float(np.exp(x[0])),
            "poses": reports,
            "dimensions_mm": dims,
            "origin_mm": (
                geometry(kind, x[start:offset])[0, :2]
                if kind == "barrel"
                else x[start : start + 2]
            ).tolist()
            if n
            else None,
            "yaw_rad": float(x[start] if kind == "barrel" else x[start + 5])
            if kind in ("box", "barrel")
            else None,
            "k1": float(x[start - 1]) if radial else 0.0,
            "landmarks": dict(zip(keys, x[offset:].reshape(-1, 3).tolist())),
        }
    maps = []
    for i, (im, *_) in enumerate(data, 1):
        label(
            im,
            "UNRESOLVED"
            if issues
            else f"H {reports[i - 1]['support_mm']:.1f} mm | "
            + " ".join(f"{z:.2f}" for z in dims)
            + " mm",
        )
        maps.append(save(out, f"map{i}.png", im))
    return {
        "status": "review",
        "estimate": solution,
        "issues": issues,
        "maps": maps,
        "log_f_sigma": float(sigma),
        "checks_px": [r["check_max_px"] for r in reports],
        "output_sha256": hashes(out),
    }
