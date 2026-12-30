import numpy as np, cv2 as cv
from autocal import find, metric_plane, axial, rectify
from vision4 import profile, save, output, check, quality


def scan(a, points, opt):
    check(a.im is not None and a.cam is None, "Open or capture an image first.")
    if opt.get("camera") and a.lens and opt["camera"] != a.lens:
        raise ValueError("Another profile is active. Reopen the original.")
    if opt.get("camera") and not a.lens:
        a.act("undistort", options=dict(camera=opt["camera"]))
    a.proposal = None
    a.info = None
    a.clicks = []
    z = find(a.im, points)
    z["source"] = a.source
    z["frame"] = a.frame
    z["camera"] = a.lens
    z["quality"] = quality(a.im)
    z["mode"] = "axis"
    H = axial(z)
    if a.lens:
        try:
            K, _ = profile(a.lens, a.im.shape[1::-1])
            H, angle = metric_plane(z, K)
            z["mode"] = "estimated_plane"
            z["scatter_deg"] = angle
        except (ValueError, np.linalg.LinAlgError) as e:
            z["plane_rejected"] = str(e)
    else:
        z["warnings"].append("uncorrected_lens")
    z["H"] = H.tolist()
    z["decision"] = "inspect_numbered_ticks_before_accept"
    z["advice"] = (
        "Check adjacent numbers differ by 1 cm, ticks perpendicular to ruler, object and scale on same plane. Reject if wrong. For off-axis distances use four corners or verified camera plane."
    )
    a.proposal = z["marks"][:2]
    a.info = z
    a.tip.set(
        "%d anchors • %d ticks • %.1f° • %s. Verify each yellow interval is 10 mm."
        % (
            len(z["marks"]),
            z["ref"].get("minor_count", 0),
            z["axis_deg"],
            "estimated plane" if z["mode"] == "estimated_plane" else "axial only",
        )
    )
    a.draw()
    return z


def apply(a):
    z = a.info
    if z["mode"] == "estimated_plane":
        check(not a.rows, "Save measurements and reopen before changing plane.")
        ref = dict(
            method="camera_plane",
            marks=z["marks"],
            points=[z["marks"][0], z["marks"][-1]],
            mm=z["ref"]["mm"],
            H=z["H"],
            px_mm=z["ref"]["px_mm"],
        )
        a.ref = ref
        a.features = []
        a.clicks = []
        a.mode = "measure"
        a.proposal = None
    else:
        from precision import compute

        ref = dict(z["ref"])
        rows = [
            dict(
                {
                    k: m[k]
                    for k in ("id", "points", "label", "requested", "edge_quality")
                    if k in m
                },
                **compute(m["points"], ref),
            )
            for m in a.rows
        ]
        a.ref = ref
        a.rows = rows
        a.mode = "measure"
        a.clicks = []
        a.proposal = None
        a.features = []
        a.last4 = {}
    a.ref["auto5"] = z
    a.tip.set(
        "Estimated plane • verify an independent perpendicular length."
        if z["mode"] == "estimated_plane"
        else "Axial calibration only. Transverse measurements are invalid."
    )
    a.draw()
    return a.state()


def export(a):
    check(a.ref is not None, "Confirm anchors first.")
    if a.ref["method"] == "plane":
        H = np.array(a.ref["H"])
        mode = "four_corners"
    else:
        z = a.ref.get("auto5")
        check(z, "Scan and confirm or select four corners.")
        H = np.array(z["H"])
        mode = z["mode"]
    image, M, scale = rectify(a.im, H, np.mean(a.ref["marks"], axis=0), a.ref["px_mm"])
    path = output("png")
    cv.imencode(".png", image)[1].tofile(path)
    data = save(
        dict(
            image=str(path),
            source=a.source,
            frame=a.frame,
            lens=a.lens,
            mode=mode,
            px_per_mm=float(scale),
            matrix=M.tolist(),
            valid_axes="X only" if mode == "axis" else "XY on reference plane",
            reference=a.ref,
        )
    )
    a.tip.set(("X only • " if mode == "axis" else "Plane • ") + str(path))
    a.last4 = data
    return data


def paint(a, im):
    z = a.info if a.proposal else (a.ref or {}).get("auto5")
    if not z or "marks" not in z:
        return
    color = (0, 205, 255) if a.proposal else (120, 255, 60)
    size = max(im.shape) / 1800
    p = np.int32(z["marks"])
    for tick in z["ref"].get("minor_marks", []):
        cv.circle(
            im, tuple(np.int32(tick)), max(2, round(1.8 * size)), (255, 170, 60), -1
        )
    cv.polylines(im, [p], False, color, max(1, round(1.6 * size)))
    for i, (q, b) in enumerate(zip(p, np.int32(z["ends"]))):
        cv.line(im, q, b, color, max(1, round(size)))
        cv.circle(im, q, max(4, round(5 * size)), color, -1)
        text = chr(65 + i % 26)
        for c, w in [((10, 10, 10), 4), (color, 1)]:
            cv.putText(
                im,
                text,
                tuple(b),
                0,
                max(0.5, size * 0.7),
                c,
                max(1, round(w * size)),
                cv.LINE_AA,
            )
