"""Refine a rigid set of shared tracks with fixed intrinsics and anchored scale."""

import cv2 as cv
import numpy as np
from scipy.optimize import least_squares

from eyes10 import check, dimensions, frame, save, spatial


def bundle(o, out):
    views = o["views"]
    check(
        2 <= len(views) <= 10 and all(v.get("checks") for v in views),
        "Use 2-10 views with independent checks",
    )
    states = [v.get("state") for v in views]
    check(
        all(isinstance(s, str) and s.strip() and s == states[0] for s in states),
        "Provide identical rigid state labels",
    )
    base = spatial(o, out)
    ids = list(base["xyz_mm"])
    check(1 <= len(ids) <= 60, "Need 1-60 accepted tracks")
    context = []
    initial = []
    for v, pose in zip(views, base["poses"]):
        _, K, d, _ = frame(v)
        r = cv.Rodrigues(np.array(pose["R"]))[0].ravel()
        initial.extend([*r, *pose["t"]])
        ix = [i for i, key in enumerate(ids) if key in v["points"]]
        check(ix, "No accepted track in a view")
        sd = float(v.get("sd_px", 1))
        check(0.05 <= sd <= 10, "Invalid view SD")
        context.append(
            (
                K,
                d,
                np.asarray(v["anchors"], float),
                np.asarray(v["checks"], float),
                ix,
                np.array([v["points"][ids[i]] for i in ix]),
                sd,
            )
        )
    start = len(initial)
    initial = np.r_[initial, np.array(list(base["xyz_mm"].values())).ravel()]

    def project(params, i, hold=False):
        K, d, a, b, ix, p, sd = context[i]
        r, t = params[6 * i : 6 * i + 6].reshape(2, 3)
        X = (
            b[:, 2:].copy()
            if hold
            else np.vstack([a[:, 2:], params[start:].reshape(-1, 3)[ix]])
        )
        uv = b[:, :2] if hold else np.vstack([a[:, :2], p])
        return cv.projectPoints(X, r, t, K, d)[0][:, 0] - uv

    def objective(x):
        return np.concatenate(
            [project(x, i).ravel() / ctx[-1] for i, ctx in enumerate(context)]
        )

    fit = least_squares(objective, initial, loss="soft_l1", x_scale="jac", max_nfev=80)
    limit = float(o.get("limit_px", 2))
    flags = []
    if not fit.success:
        flags.append("Optimizer did not converge")
    diagnostics = []
    for i, v in enumerate(views):
        before, after = [
            np.linalg.norm(project(x, i, True), axis=1) for x in [initial, fit.x]
        ]
        train = np.linalg.norm(project(fit.x, i), axis=1)
        if np.any(after > before + 0.01) or max(after.max(), train.max()) > limit:
            flags.append(f"View {i + 1}: residual or independent check regression")
        r, t = fit.x[i * 6 : i * 6 + 6].reshape(2, 3)
        K, d, a, b, ix, p, sd = context[i]
        xyz = fit.x[start:].reshape(-1, 3)[ix]
        if np.any(
            np.vstack([a[:, 2:], b[:, 2:], xyz]) @ cv.Rodrigues(r)[0][2] + t[2] <= 0
        ):
            flags.append(f"View {i + 1}: depth invalid")
        im = frame(v)[0]
        for j, pt, delta in zip(ix, p, project(fit.x, i)[-len(ix) :]):
            cv.drawMarker(
                im,
                tuple(np.rint(pt).astype(int)),
                (0, 190, 255),
                cv.MARKER_CROSS,
                12,
                2,
            )
            cv.circle(im, tuple(np.rint(pt + delta).astype(int)), 8, (0, 255, 90), 1)
            cv.putText(
                im,
                ids[j][:24],
                tuple(np.rint(pt + [10, 0]).astype(int)),
                0,
                0.5,
                (20, 80, 255),
                1,
            )
        diagnostics.append(
            dict(
                map=save(out, f"map{i + 1}.png", im),
                rvec=r.tolist(),
                translation=t.tolist(),
                before_px=before.tolist(),
                after_px=after.tolist(),
                max_training_px=float(train.max()),
            )
        )
    if base["rejected"] or base["issues"]:
        flags.append("Incomplete track coverage")
    candidate = dict(zip(ids, fit.x[start:].reshape(-1, 3)))
    dims = {
        k: [pair for pair in o.get(k, []) if set(pair) <= set(ids)]
        for k in ("lengths", "angles")
    }
    return dict(
        baseline=base,
        candidate_xyz_mm={k: v.tolist() for k, v in candidate.items()},
        candidate_dimensions=dimensions(candidate, dims),
        views=diagnostics,
        issues=flags,
        status="review" if flags else "checks_passed",
        suggested_action="Check correspondences and add oblique coverage"
        if flags
        else "Validate dimensions against separate observations",
    )
