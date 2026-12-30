from locations import DATA

"""Feature-level evidence for the agent. View semantics are supplied by the agent."""
from vision4 import read, check, np, cv, Path
from precision import reference, compute
import json, hashlib, uuid


def assess(views, targets=None, folder=None):
    root = Path(folder or DATA / "Projects" / "V6" / uuid.uuid4().hex)
    root.mkdir(exist_ok=True, parents=True)
    frames = []
    seen = set()
    groups = {}
    pairs = []
    for v in views:
        im = read(v["path"])
        h, w = im.shape[:2]
        digest = hashlib.sha256(im).hexdigest()
        duplicate = digest in seen
        seen.add(digest)
        scale = np.array([w, h]) / v.get("canvas", [w, h])

        def px(p):
            q = np.asarray(p, float) * scale
            check(
                q.shape == (2,)
                and np.isfinite(q).all()
                and (q >= 0).all()
                and (q < [w, h]).all(),
                "Invalid landmark",
            )
            return q.tolist()

        pts = {k: px(p) for k, p in v.get("points", {}).items()}
        marks = [px(p) for p in v.get("ticks", [])]
        r = reference(marks, v.get("interval_mm", 10)) if marks else None
        row = dict(
            id=len(frames) + 1,
            path=v["path"],
            view=v["view"],
            intent=v["intent"],
            limits=v.get("limits", ""),
            duplicate=duplicate,
            points=pts,
            reference=r,
            observations=[],
        )
        for f in v.get("features", []):
            name = f["name"]
            ends = f["ends"]
            check(
                len(ends) == 2 and ends[0] != ends[1],
                "Need two distinct physical landmarks",
            )
            reasons = []
            item = dict(name=name, ends=ends, frame=row["id"], reasons=reasons)
            if duplicate:
                reasons.append("duplicate")
            if not all(k in pts for k in ends):
                reasons.append("missing_endpoint")
            else:
                p = [pts[k] for k in ends]
                item["pixels"] = float(np.linalg.norm(np.subtract(*p)))
                if item["pixels"] < 5:
                    reasons.append("too_short")
                if r:
                    m = compute(p, r)
                    item["axial_projection_mm"] = m["mm"]
                    reasons.extend(m["warnings"])
                    if m["mm"] <= 0:
                        reasons.append("zero_projection")
                else:
                    reasons.append("no_scale")
            if not f.get("visible") is True:
                reasons.append("visibility_unverified")
            if not f.get("coplanar_with_ticks") is True:
                reasons.append("unknown_depth")
            if not f.get("parallel_to_ticks") is True:
                reasons.append("foreshortening_possible")
            if not v.get("ticks_verified") is True:
                reasons.append("tick_identity_unverified")
            if f.get("silhouette", False):
                reasons.append("view_dependent_extrema")
            item["role"] = "shape_only" if reasons else "metric_candidate"
            row["observations"].append(item)
            groups.setdefault(name, []).append(item)
        frames.append(row)
        # Similarity fit uses only declared registration landmarks. Never use it to infer mm.
        if duplicate or not v.get("register"):
            continue
        base = next(
            (a for a in frames[:-1] if a["view"] == row["view"] and not a["duplicate"]),
            None,
        )
        if not base:
            continue
        keys = sorted(set(pts) & set(base["points"]))
        fit = [k for k in keys if k in v["register"]]
        test = [k for k in keys if k not in fit]
        if len(fit) < 2 or not test:
            continue

        def complex_pts(a, names):
            return np.array([complex(*a["points"][k]) for k in names])

        x = complex_pts(base, fit)
        y = complex_pts(row, fit)
        dx = x - x.mean()
        if np.linalg.norm(dx) < 10:
            continue
        s = np.vdot(dx, y - y.mean()) / np.vdot(dx, dx)
        pred = s * (complex_pts(base, test) - x.mean()) + y.mean()
        err = np.abs(pred - complex_pts(row, test))
        span = max(abs(y[:, None] - y).flatten())
        if span < 10:
            continue
        for k, z in zip(test, pred):
            p = tuple(np.rint(pts[k]).astype(int))
            q = (round(z.real), round(z.imag))
            cv.line(im, p, q, (255, 255, 255), 3)
            cv.circle(im, q, 14, (0, 100, 255), 4)
            cv.circle(im, p, 8, (100, 255, 60), -1)
            cv.putText(im, k, p, cv.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
        file = root / ("registration-%d.jpg" % row["id"])
        cv.imencode(".jpg", im)[1].tofile(file)
        pairs.append(
            dict(
                source=base["id"],
                target=row["id"],
                fit=fit,
                held_out_px=dict(zip(test, err.tolist())),
                percent_of_anchor_span=dict(zip(test, (100 * err / span).tolist())),
                overlay=str(file),
            )
        )
    decisions = {}
    for name in set(targets or []) | set(groups):
        rows = groups.get(name, [])
        ok = [o for o in rows if not o["reasons"]]
        values = [o["axial_projection_mm"] for o in ok]
        status = "need_independent_views"
        if len({tuple(sorted(o["ends"])) for o in rows}) > 1:
            status = "different_landmarks"
        elif len(ok) >= 2:
            status = (
                "conflict"
                if np.ptp(values) > 0.02 * np.median(values)
                else "review_agreement"
            )
        decisions[name] = dict(
            status=status,
            candidate_frames=[o["frame"] for o in ok],
            median_mm=float(np.median(values))
            if status == "review_agreement"
            else None,
            evidence_frames=[o["frame"] for o in rows],
        )
    report = dict(
        frames=frames,
        registration=pairs,
        dimensions=decisions,
        note="Agent-supplied landmarks. Orange predicted, green observed. Residuals include perspective and picking error. Agreement is not accuracy.",
    )
    file = root / "evidence.json"
    file.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False), "utf8"
    )
    return dict(
        report=str(file),
        dimensions=decisions,
        registration=pairs,
        views=[
            {k: a[k] for k in ("id", "intent", "limits", "duplicate", "observations")}
            for a in frames
        ],
    )
