import tkinter as tk
from tkinter import filedialog as fd, simpledialog as ask
import json, time, queue, threading
from vision4 import *
from spatial4 import compare, stereo


def setup(a):
    a.busy = False
    a.features = []
    a.lens = ""
    a.last4 = {}
    a.lastCheck = 0
    a.cad = None
    menu = tk.Menu(a.r)
    a.r.config(menu=menu)

    def group(title, items):
        m = tk.Menu(menu, tearoff=0)
        menu.add_cascade(label=title, menu=m)
        for text, k in items:
            m.add_command(label=text, command=lambda k=k: ui(a, k))

    group(
        "Geometry",
        [
            ("Circle • RANSAC", "circle"),
            ("Ellipse • RANSAC", "ellipse"),
            ("Line • RANSAC", "line"),
            ("Clear geometry", "clear4"),
            ("Combine JSON measurements", "fusion"),
        ],
    )
    group(
        "Camera",
        [
            ("Check quality", "quality"),
            ("Checkerboard calibration", "calibration"),
            ("Undistort current image", "undistort"),
        ],
    )
    group(
        "3D / CAD",
        [
            ("Overlay STL • front", "front"),
            ("Overlay STL • side", "side"),
            ("Overlay STL • end", "end"),
            ("Stereo pair to PLY", "stereo"),
            ("Open results folder", "folder"),
        ],
    )


def ui(a, k):
    def camera():
        return fd.askopenfilename(
            title="Select camera profile JSON", filetypes=[("JSON", "*.json")]
        )

    opt = {}
    if k == "folder":
        import os

        os.startfile(str(ROOT))
        return
    if k in ("front", "side", "end"):
        path = fd.askopenfilename(filetypes=[("STL", "*.stl")])
        if not path:
            return
        a.cad = dict(path=path, view=k)
        k = "compare"
    if k in ("circle", "ellipse", "line", "compare"):
        if a.im is None or a.cam is not None:
            a.tip.set("Capture or open an image first.")
            return
        a.clicks = []
        a.mode = k
        a.tip.set(
            "Select top-left and bottom-right bounds aligned with the STL."
            if k == "compare"
            else "Select opposite corners around the edge with a small margin."
        )
        return
    if k in ("fusion", "calibration", "stereo"):
        paths = list(
            fd.askopenfilenames(
                title="Select files for the same specimen",
                filetypes=[
                    ("Data", "*.json" if k == "fusion" else "*.png *.jpg *.jpeg *.bmp")
                ],
            )
        )
        if not paths:
            return
        opt["files"] = paths
    if k == "fusion":
        opt["label"] = ask.askstring("Combine", "Matching dimension label across views")
        if not opt["label"]:
            return
    if k == "calibration":
        for name, title, default in [
            ("cols", "Inner corners across", 9),
            ("rows", "Inner corners down", 6),
            ("square_mm", "Square side (mm)", 20),
        ]:
            opt[name] = (ask.askfloat if name == "square_mm" else ask.askinteger)(
                "Checkerboard • at least eight views", title, initialvalue=default
            )
            if not opt[name]:
                return
    if k in ("stereo", "undistort"):
        opt["camera"] = camera()
        if not opt["camera"]:
            return
    if k == "stereo":
        opt["baseline_mm"] = ask.askfloat(
            "Camera baseline",
            "mm, enter 0 if unknown (relative output)",
            initialvalue=0,
            minvalue=0,
        )
        if opt["baseline_mm"] is None:
            return
    a.tip.set("Analyzing…")
    a.r.update_idletasks()
    if k in ("calibration", "stereo"):
        background(a, k, opt)
    else:
        a.run(k, options=opt)


def background(a, k, opt, reply=None):
    if a.busy:
        a.tip.set("3D analysis or calibration in progress.")
        if reply is not None:
            reply.put(dict(error="Busy"))
        return
    a.busy = True
    a.tip.set("Processing. You can continue inspecting images.")
    q = queue.Queue()

    def task():
        try:
            q.put((calibration if k == "calibration" else stereo)(**opt))
        except Exception as e:
            q.put(dict(error=str(e)))

    def poll():
        if q.empty():
            a.r.after(80, poll)
            return
        z = q.get()
        a.busy = False
        a.last4 = z
        if reply is not None:
            reply.put(z)
        if "error" in z:
            msg = z["error"]
        elif k == "calibration":
            msg = "RMS %.3f px • " % z["rms_px"] + z["report"]
        else:
            msg = "%d points • " % z["count"] + z["cloud"]
        a.tip.set(msg)

    threading.Thread(target=task, daemon=True).start()
    poll()


def annotate(a, im):
    for z in a.features:
        if z["kind"] == "profile":
            cv.polylines(im, [np.int32(z["poly_px"])], False, (30, 145, 255), 3)
        elif z["kind"] == "line":
            cv.line(im, *np.int32(z["segment_px"]).tolist(), (50, 200, 255), 3)
        else:
            center = tuple(np.int32(z["center_px"]))
            cv.ellipse(
                im,
                center,
                tuple(np.rint(np.array(z["axes_px"]) / 2).astype("int32")),
                z["angle_deg"],
                0,
                360,
                (50, 220, 255),
                3,
            )
            cv.drawMarker(im, center, (0, 210, 255), cv.MARKER_CROSS, 18, 2)
    if a.cad and "mask" in a.cad:
        y, x, colors = a.cad["mask"]
        im[y, x] = colors


def analyze(a, k, opt, points=None, label=""):
    o = dict(opt or {})
    if k == "fusion":
        z = fusion(**o)
        msg = (
            "Views disagree. Review before use."
            if z["median_mm"] is None
            else "Median %.3f mm • spread %.3f mm" % (z["median_mm"], z["spread_mm"])
            + (" • review" if z["review"] else "")
        )
    elif k == "calibration":
        z = calibration(**o)
        msg = "RMS %.3f px • " % z["rms_px"] + z["report"]
    elif k == "stereo":
        z = stereo(**o)
        msg = "%d points • " % z["count"] + z["cloud"]
    else:
        check(
            a.im is not None and (a.cam is None or k == "quality"),
            "Capture or open an image first.",
        )
        if k == "quality":
            z = quality(a.im, points)
            msg = " • ".join(z["suggestions"])
        elif k == "clear4":
            a.features = []
            a.cad = None
            a.mode = "measure"
            z = {}
            msg = "Geometry cleared."
        elif k == "undistort":
            check(
                not a.lens and not a.rows and not a.ref and not a.features,
                "Undistort once before measuring. Save and reopen if needed.",
            )
            K, d = profile(o["camera"], a.im.shape[1::-1])
            im = cv.undistort(a.im, K, d)
            a.reset(im, a.source)
            a.lens = o["camera"]
            f = output("png")
            cv.imencode(".png", im)[1].tofile(f)
            z = dict(image=str(f), camera=a.lens)
            msg = "Undistorted. Recalibrate the ruler."
        elif k == "compare":
            if not o and a.cad:
                o = {x: a.cad[x] for x in ("view", "path")}
            check(not (a.lens and o.get("xyz")), "PnP requires the original image.")
            z = compare(a.im, points=points, **o)
            pic = read(z["overlay"])
            y, x = np.where(np.any(pic != a.im, axis=2))
            a.cad = dict(
                view=o.get("view", "front"),
                path=o["path"],
                mask=(y, x, pic[y, x]),
                result=z,
            )
            msg = "STL within 3 px: %.1f%% • red = distant • shape only" % (
                100 * z["within_3px"]
            )
        elif k in ("circle", "ellipse", "line"):
            z = geometry(a.im, points, k, a.ref)
            z.update(
                label=label,
                roi=points,
                source=a.source,
                frame=a.frame,
                lens=a.lens,
                reference=a.ref,
            )
            save(z)
            a.features.append(z)
            if k == "line":
                msg = "Line %.2f° • %d points" % (z["angle_deg"], z["inliers"])
            else:
                unit = "mm" if "axes_mm" in z else "px"
                msg = (
                    "%.2f × %.2f " % tuple(z["axes_" + unit])
                    + unit
                    + " • cung %.0f%% • " % (100 * z["coverage"])
                    + ", ".join(z["warnings"])
                )
        else:
            raise ValueError("Unknown action")
    a.last4 = z
    a.tip.set(msg)
    a.draw()
    return z
