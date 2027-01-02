from locations import DATA

"""Local, revisioned observations. Geometry lives in image coordinates."""
from pathlib import Path
import audit9
import studio_video
import json, uuid, hashlib, copy, base64
import cv2 as cv, numpy as np
from precision import compute
from vision4 import quality

ROOT = DATA / "Projects" / "V8"
VIDEO_ROOT = studio_video.studio_dir() / "Projects" / "V8"


def project_files():
    return {
        p.parent.name: p
        for root in (ROOT, VIDEO_ROOT)
        for p in root.glob("P*/project.json")
    }


def video_workspace(a):
    """Keep normal projects intact when first opening a clip or webcam snapshot."""
    if a.book.get("video_workspace"):
        return
    if a.book["views"]:
        persist(a)
    a.book = fresh()
    a.book.update(name="Video", video_workspace=True)
    a.active = None


def uid(prefix):
    return prefix + uuid.uuid4().hex[:10]


def fresh():
    return dict(id=uid("P"), name="New project", views={}, groups={})


def directory(a):
    root = VIDEO_ROOT if a.book.get("video_workspace") else ROOT
    return root / a.book["id"]


def persist(a):
    d = directory(a)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "project.tmp"
    tmp.write_text(json.dumps(a.book, ensure_ascii=False, allow_nan=False), "utf8")
    tmp.replace(d / "project.json")
    if a.book["views"]:
        a.audit = audit9.schedule(d, (d / "project.json").read_text("utf8"))


def capture(a):
    if a.im is None or a.cam is not None:
        raise ValueError("Open an image or capture a frame first.")
    d = directory(a)
    d.mkdir(parents=True, exist_ok=True)
    sha = hashlib.sha256(a.im).hexdigest()
    file = sha + ".png"
    if not (d / file).exists():
        cv.imencode(".png", a.im)[1].tofile(d / file)
    for row in a.rows + a.features:
        row.setdefault("id", uid("F"))
    if not a.active:
        a.active = uid("I")
    a.book["views"][a.active] = copy.deepcopy(
        dict(
            pins=a.book["views"].get(a.active, {}).get("pins", []),
            file=file,
            source=a.source,
            frame=a.frame,
            **(
                {"video_stamp": a.video_stamp, "last_frame": int(a.slider["to"])}
                if getattr(a, "video", None) and getattr(a, "video_stamp", None)
                else {}
            ),
            lens=a.lens,
            ref=a.ref,
            features=a.features,
            rows=a.rows,
            size=list(a.im.shape[1::-1]),
        )
    )
    persist(a)
    return a.active


def records(a):
    return {
        f["id"]: (i, f)
        for i, v in a.book["views"].items()
        for f in v["features"] + v["rows"]
    }


def restore(a, i):
    if a.cam is not None:
        raise ValueError("Stop the camera first.")
    v = copy.deepcopy(a.book["views"][i])
    im = cv.imdecode(np.fromfile(directory(a) / v["file"], np.uint8), 1)
    if im is None or hashlib.sha256(im).hexdigest() + ".png" != v["file"]:
        raise ValueError("Project image changed.")
    a.reset(im, v["source"])
    a.active = i
    a.frame = v["frame"]
    a.video = a.video_stamp = None
    if "video_stamp" in v:
        try:
            if studio_video.stamp(v["source"]) == v["video_stamp"]:
                a.video, a.video_stamp = v["source"], v["video_stamp"]
        except OSError:
            pass  # Keep the verified project PNG available without the original clip.
    a.slider.config(to=v.get("last_frame", 0) if a.video else 0)
    a.slider.set(a.frame if a.video else 0)
    a.lens = v["lens"]
    a.ref = v["ref"]
    a.features = v["features"]
    a.rows = v["rows"]
    a.mode = "measure" if a.ref else "calibrate"
    a.draw()


def profile(a, roi):
    from vision4 import region

    sub, origin = region(a.im, roi)
    edges = cv.Canny(
        cv.GaussianBlur(cv.cvtColor(sub, cv.COLOR_BGR2GRAY), (5, 5), 1), 35, 95
    )
    contours = cv.findContours(edges, cv.RETR_LIST, cv.CHAIN_APPROX_NONE)[0]
    if not contours:
        raise ValueError("No edge found.")
    p = max(contours, key=lambda x: cv.arcLength(x, False))
    if len(p) < 12:
        raise ValueError("Edge too short.")
    q = cv.approxPolyDP(p, 0.75, False)[:, 0] + origin
    return dict(
        id=uid("F"),
        kind="profile",
        roi=roi,
        poly_px=q.tolist(),
        warnings=["visible_edge_only"],
    )


def export(a, f, i):
    if "poly_px" not in f and "segment_px" not in f:
        raise ValueError("Select a line or profile.")
    p = np.array(f.get("poly_px", f.get("segment_px")), float)
    ref = a.book["views"][i]["ref"]
    unit = "px"
    if ref and ref["method"] == "plane":
        xy = cv.perspectiveTransform(p[None], np.array(ref["H"]))[0]
        if np.all(xy >= 0) and np.all(xy <= [ref["mm"], ref["height_mm"]]):
            p = xy
            unit = "mm"
    dest = directory(a) / (f["id"] + "_" + unit)
    np.savetxt(
        dest.with_suffix(".csv"),
        p,
        delimiter=",",
        header="x_" + unit + ",y_down_" + unit,
        comments="",
    )
    dxf = [
        "0",
        "SECTION",
        "2",
        "HEADER",
        "9",
        "$INSUNITS",
        "70",
        "4" if unit == "mm" else "0",
        "0",
        "ENDSEC",
        "0",
        "SECTION",
        "2",
        "ENTITIES",
        "0",
        "LWPOLYLINE",
        "100",
        "AcDbEntity",
        "8",
        "0",
        "100",
        "AcDbPolyline",
        "90",
        str(len(p)),
        "70",
        "0",
    ]
    for x, y in p:
        dxf.extend(["10", str(x), "20", str(-y)])
    dest.with_suffix(".dxf").write_text(
        "\n".join(dxf + ["0", "ENDSEC", "0", "EOF", ""]), "ascii"
    )
    return dict(
        dxf=str(dest) + ".dxf",
        csv=str(dest) + ".csv",
        unit=unit,
        warning="Projected boundary only. Confirm coplanarity before CAD. DXF Y up.",
    )


def action(a, k, o):
    b = a.book
    views = b["views"]
    ids = o.get("ids", [])
    rec = records(a)
    if k == "projects":
        return dict(
            projects=[
                p.parent.name
                for p in sorted(
                    project_files().values(),
                    key=lambda x: x.stat().st_mtime,
                    reverse=True,
                )[:50]
            ]
        )
    if k in ("new", "open"):
        if a.cam is not None:
            raise ValueError("Stop the camera first.")
        z = fresh()
        if k == "open":
            key = o["id"]
            p = project_files().get(key)
            if not p:
                raise ValueError("Invalid project ID")
            z = json.loads(p.read_text("utf8"))
            if z["id"] != key:
                raise ValueError("Project mismatch")
        else:
            z["name"] = o.get("name") or z["name"]
        if a.im is not None:
            capture(a)
        a.book = z
        a.reset(None, "")
        a.c.delete("all")
        a.note.set("")
        a.video = None
        if z["views"]:
            restore(a, next(reversed(z["views"])))
        persist(a)
        return action(a, "summary", {})
    if k == "review":
        return audit9.schedule(
            directory(a), json.dumps(b, ensure_ascii=False), True, bool(o.get("zip"))
        )
    if k == "annotate":
        changes = {}
        for item in o["items"]:
            i = item.get("view", a.active)
            v = views[i]
            pins = changes.setdefault(i, list(v.get("pins", [])))
            if item.get("pop"):
                if pins:
                    pins.pop()
                continue
            text = item["text"].strip()
            xy = np.asarray(item["point"], float)
            if (
                xy.shape != (2,)
                or not np.all((xy >= 0) & (xy < v["size"]))
                or not text
                or len(text) > 300
            ):
                raise ValueError("Check point and note (1–300 characters)")
            pins.append(
                dict(point=xy.tolist(), text=text, author=o.get("author", "user"))
            )
        for i, pins in changes.items():
            views[i]["pins"] = pins
        persist(a)
        a.draw()
        return dict(views=len(changes))
    if k == "save":
        if a.im is None:
            persist(a)
        active = capture(a) if a.im is not None else None
        return dict(
            view=active,
            project=b["id"],
            path=str(directory(a)),
            **(a.audit.result() if views else {}),
        )
    if k == "select":
        if o["id"] not in views:
            raise ValueError("Image unavailable")
        if a.im is not None:
            capture(a)
        restore(a, o["id"])
        return dict(view=a.active)
    if k == "summary":
        return dict(
            project=b["id"],
            name=b["name"],
            active=a.active,
            views={
                i: [
                    Path(v["source"]).name,
                    len(v["features"]),
                    len(v["rows"]),
                    (v["ref"] or {}).get("method"),
                ]
                for i, v in views.items()
            },
            groups={i: g["name"] for i, g in b["groups"].items()},
        )
    if k == "group":
        if not ids or any(i not in rec for i in ids) or not o.get("name", "").strip():
            raise ValueError("Provide a group name and valid IDs")
        i = uid("G")
        b["groups"][i] = dict(
            name=o["name"],
            ids=list(dict.fromkeys(ids)),
            named_by=o.get("author", "agent"),
        )
        persist(a)
        return dict(id=i, **b["groups"][i])
    if k == "rank":
        scores = []
        for feature in b["groups"][o["id"]]["ids"]:
            if feature not in rec:
                continue
            i, f = rec[feature]
            v = views[i]
            im = cv.imdecode(np.fromfile(directory(a) / v["file"], np.uint8), 1)
            p = np.array(f.get("roi", f.get("points")), float)
            lo = np.maximum(0, np.floor(p.min(0) - 12)).astype(int)
            hi = np.minimum(v["size"], np.ceil(p.max(0) + 13)).astype(int)
            q = quality(im[lo[1] : hi[1], lo[0] : hi[0]])
            span = float(np.linalg.norm(np.ptp(p, axis=0)))
            score = (
                span
                * min(1, q["laplacian_var"] / 45)
                * (1 - q["dark_fraction"] - q["bright_fraction"])
            )
            scores.append(
                dict(
                    view=i,
                    id=feature,
                    pixels=round(span, 1),
                    score=round(score, 2),
                    warnings=f.get("warnings", []),
                )
            )
        return dict(
            inspection_only=True, ranked=sorted(scores, key=lambda x: -x["score"])
        )
    if k == "coverage":
        result = {}
        for i, g in b["groups"].items():
            valid = [rec[x][0] for x in g["ids"] if x in rec]
            count = len({views[j]["file"] for j in valid})
            result[i] = dict(
                distinct_images=count,
                missing=[x for x in g["ids"] if x not in rec],
                request="Add a different viewing direction with scale on the feature plane"
                if count < 2
                else "Check baseline and depth",
            )
        return dict(
            groups=result, unscaled=[i for i, v in views.items() if not v["ref"]]
        )
    if k == "query":
        out = {}
        for i in ids or [x for x, (j, f) in rec.items() if j == a.active][:50]:
            if i in b["groups"]:
                out[i] = b["groups"][i]
                continue
            j, f = rec[i]
            out[i] = dict(
                view=j,
                **{
                    x: y
                    for x, y in f.items()
                    if o.get("detail")
                    or x
                    in (
                        "kind",
                        "label",
                        "mm",
                        "warnings",
                        "metric",
                        "angle_deg",
                        "axes_px",
                        "center_px",
                    )
                },
            )
        return out
    if k == "export":
        return export(a, rec[ids[0]][1], rec[ids[0]][0])
    if k == "relate":
        (i, x), (j, y) = [rec[z] for z in ids]
        if i != j:
            raise ValueError("Compare within the same image only")
        if "segment_px" in x and "segment_px" in y:
            t = abs((x["angle_deg"] - y["angle_deg"] + 90) % 180 - 90)
            return dict(
                parallel_error_deg=t, perpendicular_error_deg=90 - t, space="image"
            )
        return dict(
            center_offset_px=float(
                np.linalg.norm(np.subtract(x["center_px"], y["center_px"]))
            ),
            space="image",
        )
    if a.im is None or a.cam is not None:
        raise ValueError("Still image required")
    if k == "crop":
        from vision4 import region

        im, offset = region(a.im, o["roi"])
        return dict(
            offset=offset.tolist(),
            png=base64.b64encode(cv.imencode(".png", im)[1]).decode(),
        )
    if k == "profile":
        z = profile(a, o["roi"])
        a.features.append(z)
        capture(a)
        a.draw()
        return dict(id=z["id"], vertices=len(z["poly_px"]), unit="px")
    if k == "batch":
        if not a.ref:
            raise ValueError("Uncalibrated")
        rows = []
        for e in o["items"]:
            p = np.array(e["points"], float)
            if (
                p.shape != (2, 2)
                or not np.all((p >= 0) & (p < a.im.shape[1::-1]))
                or np.linalg.norm(p[0] - p[1]) < 1
            ):
                raise ValueError("Invalid coordinates")
            rows.append(
                dict(
                    id=uid("F"),
                    label=e.get("label", ""),
                    points=p.tolist(),
                    **compute(p, a.ref),
                )
            )
        a.rows.extend(rows)
        capture(a)
        a.draw()
        return action(a, "query", dict(ids=[x["id"] for x in rows]))
    raise ValueError(k)
