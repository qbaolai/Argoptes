"""Conditional observations. The agent supplies physical IDs and geometry."""

from itertools import combinations

import cv2 as cv
import numpy as np

from eyes10 import check, read


def focal(groups, c):
    # Assume square pixels, zero skew and known principal point.
    vp = []
    for lines in groups:
        p = np.asarray(lines, float) - c
        check(
            p.ndim == 3 and p.shape[1:] == (2, 2) and len(p) >= 2,
            "Each direction needs two or more edge segments",
        )
        a = np.concatenate([p, np.ones((*p.shape[:2], 1))], axis=2)
        l = np.cross(a[:, 0], a[:, 1])
        n = np.linalg.norm(l[:, :2], axis=1)
        check(min(n) > 4, "Short edge")
        l = l / n[:, None]
        check(
            np.linalg.matrix_rank(l[:, :2]) == 2 and np.linalg.cond(l[:, :2]) < 500,
            "Vanishing point at or near infinity",
        )
        vp.append(np.linalg.lstsq(l[:, :2], -l[:, 2], rcond=None)[0])
    estimates = [float(-a @ b) for a, b in combinations(vp, 2)]
    check(estimates and min(estimates) > 0, "Inconsistent orthogonal directions")
    f = np.sqrt(estimates)
    return {
        "f_px": float(np.median(f)),
        "pair_f_px": f.tolist(),
        "vanishing_pixels": (np.array(vp) + c).tolist(),
        "spread_fraction": float(np.ptp(f) / np.median(f)),
    }


def probe(o, out):
    rows = []
    flags = [
        "Inspect the supplied edge IDs and check the common plane. Focal estimates assume a pinhole camera."
    ]
    for v in o["views"]:
        im = read(v["path"])
        h, w = im.shape[:2]
        row = {}
        if "orthogonal" in v:
            check(
                2 <= len(v["orthogonal"]) <= 3,
                "Need 2 or 3 mutually orthogonal families",
            )
            row.update(
                focal(v["orthogonal"], np.asarray(v.get("principal", [w / 2, h / 2])))
            )
            if len(row["pair_f_px"]) == 1 or row["spread_fraction"] > 0.05:
                flags.append("Weak or inconsistent focal estimate")
        if "corners" in v:
            pts = np.array(v["corners"], np.float32).reshape(-1, 2)
            check(
                np.all((pts >= 8) & (pts < [w - 8, h - 8])),
                "Corners need an eight pixel margin",
            )
            refined = cv.cornerSubPix(
                cv.cvtColor(im, cv.COLOR_BGR2GRAY),
                pts.copy(),
                (6, 6),
                (-1, -1),
                (3, 40, 0.001),
            )
            row.update(
                corners_px=refined.tolist(),
                shift_px=np.linalg.norm(refined - pts, axis=1).tolist(),
            )
        if "marker" in v:
            m = v["marker"]
            size = float(m["side_mm"])
            check(
                size > 0 and m.get("coplanar") is True,
                "Confirm coplanar marker and physical side",
            )
            ar = cv.aruco
            params = ar.DetectorParameters()
            params.cornerRefinementMethod = ar.CORNER_REFINE_SUBPIX
            corners, ids, _ = ar.ArucoDetector(
                ar.getPredefinedDictionary(ar.DICT_4X4_50), params
            ).detectMarkers(im)
            selected = [q for q, k in zip(corners, np.ravel(ids)) if k == m["id"]]
            check(len(selected) == 1, "Need exactly one matching marker")
            H = cv.getPerspectiveTransform(
                selected[0].reshape(4, 2),
                np.float32([[0, 0], [size, 0], [size, size], [0, size]]),
            )
            q = np.asarray(m["points"], float).reshape(-1, 2)
            check(np.all((q >= 0) & (q < [w, h])), "Points outside image")
            row.update(
                marker_px=selected[0].tolist(),
                plane_mm=cv.perspectiveTransform(q[None], H)[0].tolist(),
            )
            flags.append("Verify printed marker dimensions and an independent length")
        check(row, "No observation requested")
        rows.append(row)
    check(rows, "No views")
    return {"status": "review", "views": rows, "issues": flags}


def network(o, out=None):
    # A scale node belongs to ONE rectified region and pose. Dimension nodes
    # can be shared across regions. Solve log(px) = log(mm) + log(px/mm).
    rows = o["readings"]
    anchors = o["anchors"]
    keys = sorted({r["feature"] for r in rows})
    scales = sorted({r["region"] for r in rows})
    n = len(keys)
    check(
        n and anchors and n + len(scales) <= 200 and len(rows) <= 2000,
        "Missing or oversized network",
    )
    A = []
    y = []
    sd = []
    seen = set()
    for r in rows:
        pair = r["region"], r["feature"]
        check(pair not in seen, "Repeated observation in same region")
        seen.add(pair)
        a = np.zeros(n + len(scales))
        a[keys.index(r["feature"])] = 1
        a[n + scales.index(r["region"])] = 1
        A.append(a)
        y.append(r["px"])
        sd.append(r["sd_px"])
    for k, (val, s) in anchors.items():
        a = np.zeros(n + len(scales))
        a[keys.index(k)] = 1
        A.append(a)
        y.append(val)
        sd.append(s)
    y = np.array(y, float)
    sd = np.array(sd, float)
    check(
        np.all(y > 0) and np.all(sd > 0) and np.isfinite(y + sd).all(),
        "Positive lengths and uncertainties required",
    )
    J = np.array(A) * (y / sd)[:, None]
    b = np.log(y) * y / sd
    x, _, rank, _ = np.linalg.lstsq(J, b, rcond=1e-10)
    check(rank == len(x), "Disconnected scale. Supply an anchor or shared feature")
    inv = np.linalg.pinv(J)
    C = inv @ inv.T
    lengths = np.exp(x[:n])
    cov = C[:n, :n] * np.outer(lengths, lengths)
    flags = [
        "Local propagation assumes independent measurement noise and common scale within each rectified region. Check depth bias."
    ]
    residual = J @ x - b
    if len(y) == rank:
        flags.append("No redundant constraints")
    if max(abs(residual)) > 3:
        flags.append("Inconsistent constraints, inspect residuals")
    report = {}
    for name, coeff in o.get("sums", {}).items():
        a = np.zeros(n)
        for k, v in coeff.items():
            a[keys.index(k)] = v
        report[name] = {
            "mm": float(a @ lengths),
            "sd_mm": float(np.sqrt(max(0, a @ cov @ a))),
        }
    # Rank repeat measurements with a known local scale by total variance reduction.
    gain = np.sum(cov**2, axis=0) / (
        np.diag(cov) + float(o.get("next_sd_mm", 0.5)) ** 2
    )
    # For a specified linear dimension q=g.T @ lengths, reducing trace can
    # waste views on unrelated dimensions. A failed view has zero benefit.
    goal = o.get("goal")
    g = np.zeros(n)
    if goal is not None:
        check(
            isinstance(goal, dict) and goal and set(goal) <= set(keys),
            "Specify a known nonempty goal",
        )
        for name, value in goal.items():
            g[keys.index(name)] = value
        check(
            np.isfinite(g).all() and np.linalg.norm(g) > 0,
            "Use finite nonzero goal coefficients",
        )
    plans = []
    for name, pose in o.get("candidate_views", {}).items():
        expected = pose["sd_mm"]
        check(len(expected) > 0, "Specify visible feature errors")
        idx = [keys.index(k) for k in expected]
        noise = np.asarray(list(expected.values()), float)
        shared = float(pose.get("scale_fraction", 0))
        check(
            np.all(np.isfinite(noise) & (noise > 0))
            and np.isfinite(shared)
            and shared >= 0,
            "Invalid pose noise",
        )
        common = shared * lengths[idx]
        block = cov[np.ix_(idx, idx)] + np.diag(noise**2) + np.outer(common, common)
        reduction = cov[:, idx] @ np.linalg.solve(block, cov[idx, :])
        cost = float(pose.get("seconds", 1))
        chance = float(pose.get("visibility", 1))
        check(0 < cost <= 1e6 and 0 <= chance <= 1, "Invalid seconds or visibility")
        improvement = float(g @ reduction @ g if goal else np.trace(reduction))
        plans.append(
            dict(
                view=name,
                seconds=cost,
                visibility=chance,
                expected_gain_mm2_per_second=chance * max(0, improvement) / cost,
                goal_sd_after_success_mm=float(
                    np.sqrt(max(0, g @ (cov - reduction) @ g))
                )
                if goal
                else None,
                variance_gain_mm2=float(np.trace(reduction)),
                posterior_sd_mm=np.sqrt(
                    np.maximum(0, np.diag(cov - reduction))
                ).tolist(),
            )
        )
    return {
        "ranked_views": sorted(plans, key=lambda t: -t["expected_gain_mm2_per_second"]),
        "inconsistent": bool(max(abs(residual)) > 3),
        "goal_sd_mm": float(np.sqrt(max(0, g @ cov @ g))) if goal else None,
        "status": "review",
        "features": keys,
        "mm": lengths.tolist(),
        "sd_mm": np.sqrt(np.diag(cov)).tolist(),
        "cov_mm2": cov.tolist(),
        "px_per_mm": dict(zip(scales, np.exp(x[n:]).tolist())),
        "residual_sigma": residual.tolist(),
        "sums": report,
        "next_feature": [keys[i] for i in np.argsort(-gain) if keys[i] not in anchors],
        "issues": flags,
    }
