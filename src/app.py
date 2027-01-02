import sys, os, time, json, math, threading, queue, socket, secrets, subprocess
from pathlib import Path
from locations import DATA as D

port = int(os.environ.get("ARGOPTES_TEST_PORT", "48973"))
if not 1024 <= port <= 65535:
    raise ValueError("Invalid test port")
addr = ("127.0.0.1", port)
key = D / ".session"


def call(action, **args):
    with socket.create_connection(addr, timeout=2) as s:
        s.settimeout(300)
        s.sendall((json.dumps([key.read_text(), action, args]) + "\n").encode())
        return json.loads(s.makefile("rb").readline())


def start():
    try:
        return call("show")
    except OSError:
        subprocess.Popen(
            [sys.executable]
            + ([] if getattr(sys, "frozen", False) else [__file__])
            + ["--desktop"],
            creationflags=0x08000000,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(60):
            time.sleep(0.2)
            try:
                return call("show")
            except OSError:
                pass
        raise RuntimeError("Cannot start Argoptes")


def server():
    import evidence6, multiview7  # Load bundled OpenCV before SDK dependencies
    from mcp.server.fastmcp import FastMCP
    from mcp.server.fastmcp.utilities.types import Image

    m = FastMCP(
        "Argoptes",
        instructions="""When the user wants to recreate a physical object, open_argoptes first. Check status before replacing work. Use engineering_eyes for region inspection, metrology, cloud fits and locked-pose CAD revision audits. For multiple photos run eyes survey first, then inspect each for intended features and occlusions, then use evidence before fusion or CAD. Preserve shape-only observations, distinguish priors from measurements and reserve independent check points. Avoid fusion when evidence flags missing geometry. Use multiview with a candidate STL on a draft and compare a revised model against the same prior, with held-out views. Guide user in their language via guide and chat to supply photos, video or webcam permission. Keep a metric ruler in the same plane, camera normal to it. Use preview, select best frame, run vision scan5 with known matching lens profile first if available. Read the printed numbers in preview. Check shadows, foreshortening, ruler height, clipping and axis alignment. If spacing is ambiguous, use numbered manual anchors or request another photo. Only accept consecutive 10 mm marks. Never infer precise XY from axial mode. Verify camera plane with independent dimension, measure visible features, export each view before switching. Ask for missing critical dimensions, never invent depths. Use workspace summary and query by ID to minimize tokens. Assign semantic group names yourself. Annotated originals and measurements are archived automatically for manual review. Use descriptive labels in batch, save once before CAD and include the returned index in handoff. Use review with zip only when needed. Report estimates and assumptions.""",
    )

    @m.tool()
    def open_argoptes() -> dict:
        """Open/focus desktop for real object reconstruction, ruler photo or webcam measurement. Start here before SolidCraft."""
        return start()

    @m.tool()
    def control(
        action: str,
        points: list[list[float]] | None = None,
        path: str = "",
        mm: float = 10,
        label: str = "",
        index: int = 0,
        height_mm: float = 0,
    ) -> dict:
        """Actions: status, guide (label=instruction), browse, load (absolute image/video path, index=frame), frame (index), camera (index, only with user consent, poll status until camera_ready or camera=false), snap, record (silent AVI), stop, mode (label=auto/calibrate/measure/plane/edge/multi), auto (2 opposite ROI corners around horizontal/vertical metric ticks), accept (verify numbered 1 cm visually), multi (3+ ordered evenly spaced marks, mm PER interval, measures projection along ruler only), calibrate (2 tick points, mm=10 default), measure (2 endpoints, label), edge (two approximate edge points, inspect response for subpixel shifts), plane (4 cyclic rectangle corners, mm=first edge, height_mm=second edge, coplanar only). Prefer multi with 4+ numbered marks for axial lengths. Check warnings and loo_rmse_mm. Do not infer depth. Other actions: undo, export, hide. Coordinates in ORIGINAL image pixels. For manual UI mode set mm and label via UI or use calibrate directly. Confirm auto visually before accept. Only coplanar, front-facing lengths valid. Export JSON and PNG. No calibration reuse across frames."""
        return call(
            action,
            points=points,
            path=path,
            mm=mm,
            label=label,
            index=index,
            height_mm=height_mm,
        )

    @m.tool()
    def preview(annotated: bool = True) -> Image:
        """See current photo with optional overlays. Scale preview pixels to original using status dimensions."""
        import base64

        r = call("preview", annotated=annotated)
        if "error" in r:
            raise ValueError(r["error"])
        return Image(data=base64.b64decode(r["jpg"]), format="jpeg")

    @m.tool()
    def vision(
        action: str,
        options: dict | None = None,
        points: list[list[float]] | None = None,
        label: str = "",
    ) -> dict:
        """scan5 on loaded photo auto-detects metric ticks at arbitrary angle. Optional points=two ROI corners, options.camera=matching JSON for undistortion FIRST. Inspect preview, confirm each adjacent long mark is 10 mm by numbers and verify coplanarity before control accept. Use rectify5 after acceptance or manual 4 corners to export PNG and transform JSON. Axis mode ONLY measures along X. Other actions. quality: optional ROI. circle/ellipse/line: two opposite ROI corners on loaded photo, label optional. clear4 clears fits. calibration: options {files:[8+ chessboard photos],cols:9,rows:6,square_mm:20} inner corners. undistort: {camera:profile JSON path} before measurements, use original same device and resolution. fusion: {files:[dimensions.json paths],label:exact same physical dimension}. compare: binary STL {path,view:front/side/end} and top-left,bottom-right box points for orthographic silhouette, or {path,camera,xyz:[[x,y,z],...]} and 6+ corresponding noncoplanar image points for PnP. stereo: {files:[two original overlapping photos],camera,baseline_mm:0,boxes:optional two ROI boxes in undistorted pixels}. 0 gives relative units. Output sparse scene PLY, not CAD. Check warnings. Use status for latest fit, preview for overlays."""
        return call(action, options=options, points=points, label=label)

    @m.tool()
    def evidence(views: list[dict], targets: list[str] | None = None) -> dict:
        """Review static photos as a set after visual inspection. Per view supply path, view (same orientation group), intent, limits, optional canvas [width,height] for scaled preview, points {physical_id:[x,y]}, ticks [[x,y],...] consecutive 10mm centres, interval_mm, ticks_verified, features [{name,ends:[id,id],visible,coplanar_with_ticks,parallel_to_ticks,silhouette}]. Omit hidden points. Only assert booleans with independent evidence. For repeated views give register=[2+ widely spaced point IDs] on later views, other shared points test similarity against first. targets lists wanted dimensions. Check reasons and overlays before CAD. Never promote silhouette, pixel residual or axial projection to 3D length."""
        from evidence6 import assess

        return assess(views, targets)

    @m.tool()
    def multiview(
        reference_stl: str, views: list[dict], candidate_stl: str = ""
    ) -> dict:
        """Fit shared perspective cameras to a binary STL prior. Supply views with path, canvas [width,height], angle [azimuth from -Y toward +X, elevation degrees], outline polygon, ignore list of occluder polygons and holdout boolean. Use evidence first. Reserve complete photos. With candidate_stl compare as-is, otherwise evaluate the reference only. No geometry changes. Review all regressions and manual masks. White observed, orange prior, green candidate. Raw geometry only. Retain analytic rigid parts in CAD."""
        from multiview7 import reconstruct
        import uuid

        return reconstruct(
            reference_stl,
            views,
            D / "Projects" / "V7" / uuid.uuid4().hex,
            candidate_stl or reference_stl,
        )

    @m.tool()
    def workspace(action: str, options: dict | None = None) -> dict:
        """Persistent vision projects. Auto-archives marked images locally. save waits and returns index. review {zip?:true} regenerates missing sheets. annotate {items:[{view?:ID,point:[x,y],text:string}]} batches optional pins or {pop:true} per view. Use existing batch labels first. Start desktop first. projects, new {name}, open/select {id} project/view, summary, save, query {ids?,detail?:bool} default first 50 active features, group {name,ids} agent-assigned semantic label for existing features across views, coverage, rank {id:group ID} by apparent resolution and image quality for inspection only, batch {items:[{label,points:[[x,y],[x,y]]}]} calibrated active image only, profile {roi:[[x,y],[x,y]]} longest visible edge, relate {ids:[two line IDs or two center IDs]} same image only, export {ids:[line or profile ID]} DXF/CSV. Use control load and vision fits. Geometry is observation only. Never interpret pixel relations as confirmed spatial constraints."""
        opt = dict(options or {})
        opt["author"] = "agent"
        return call("workspace", label=action, options=opt)

    @m.tool()
    def detail_crop(roi: list[list[float]]) -> Image:
        """Native unannotated pixels within two opposite corners in active image. Use small regions."""
        import base64

        z = call("workspace", label="crop", options=dict(roi=roi))
        if "error" in z:
            raise ValueError(z["error"])
        return Image(data=base64.b64decode(z["png"]), format="png")

    import register10

    register10.register(m)
    m.run()


if __name__ == "__main__" and sys.argv[1:] not in ([], ["--desktop"], ["--mcp"]):
    if sys.argv[1:] == ["--version"]:
        print("Argoptes 1.0.0-rc.19")
    else:
        import eyes_cli
    sys.exit()
if __name__ == "__main__" and "--mcp" in sys.argv:
    server()
    sys.exit()
import tkinter as tk
from tkinter import filedialog
import numpy as np, cv2, base64
from PIL import Image, ImageTk
from ruler import detect
import panel4, smart5, studio8, memory8, studio_video, vision4
from precision import reference, compute, plane, snap


def ticks(im, a, b):
    return detect(im, a, b)[0]


class App:
    def __init__(self, r):
        self.r = r
        self.info = None
        self.count = 3
        self.zoom = 1
        self.focus = None
        r.title("Argoptes")
        r.geometry("1170x760")
        r.configure(bg="#10161d")
        self.im = self.cam = self.writer = self.video = self.proposal = self.ref = None
        self.video_stamp = self.live_task = self.hints = None
        self.source = ""
        self.frame = 0
        self.rows = []
        self.clicks = []
        self.mode = "calibrate"
        self.tip = tk.StringVar(
            value="Keep the ruler in the measurement plane. Face the camera straight on and show at least 20 mm."
        )
        self.note = tk.StringVar()
        self.height = tk.StringVar(value="")
        self.length = tk.StringVar(value="10")
        self.name = tk.StringVar()
        panel4.setup(self)
        studio8.setup(self)
        r.protocol("WM_DELETE_WINDOW", self.close)

    def close(self):
        panel = self.ui.video_panel
        if panel and panel.cancel is not None:
            panel.close()
            self.r.after(150, self.close)
            return
        try:
            self.stop()
        finally:
            self.r.destroy()

    def run(self, k, **d):
        try:
            if self.busy and k == "workspace":
                raise ValueError("Analysis in progress. Please wait.")
            if k == "workspace":
                z = memory8.action(self, d["label"], d.get("options") or {})
                if d["label"] in ("open", "new", "group", "save", "batch", "profile"):
                    studio8.refresh(self)
                if d["label"] == "select":
                    studio8.mark(self)
                if d["label"] == "save":
                    self.tip.set("Saved " + z.get("index", z["path"]))
                return z
            if k == "profile":
                return self.run(
                    "workspace", label="profile", options={"roi": d["points"]}
                )
            z = self.act(k, **d)
            if (
                self.im is not None
                and self.cam is None
                and (
                    k
                    in (
                        "load",
                        "browse",
                        "snap",
                        "accept",
                        "undo",
                        "clear4",
                        "undistort",
                    )
                    or (
                        d.get("points")
                        and k
                        in (
                            "edge",
                            "measure",
                            "multi",
                            "plane",
                            "calibrate",
                            "circle",
                            "line",
                            "ellipse",
                        )
                    )
                )
            ):
                memory8.capture(self)
                studio8.refresh(self)
            if k in ("frame", "stop", "camera"):
                studio8.refresh(self)
            if isinstance(z, dict) and "measurements" in z and not self.cam:
                z = self.state()
            return z
        except Exception as e:
            self.ui.problem(str(e))
            return {"error": str(e)}

    def fit(self):
        self.zoom = 1
        self.focus = None
        self.draw()

    def wheel(self, e):
        if self.im is None or self.cam is not None:
            return
        old = self.zoom
        self.zoom = max(1, min(16, old * (1.5 if e.delta > 0 else 1 / 1.5)))
        self.focus = (
            (e.x - self.dx + (self.c.winfo_width() / 2 - e.x) * old / self.zoom)
            / self.s,
            (e.y - self.dy + (self.c.winfo_height() / 2 - e.y) * old / self.zoom)
            / self.s,
        )
        self.draw()

    def click(self, e):
        if self.im is None or self.cam is not None:
            return
        p = [(e.x - self.dx) / self.s, (e.y - self.dy) / self.s]
        if not (0 <= p[0] < self.im.shape[1] and 0 <= p[1] < self.im.shape[0]):
            return
        if not self.ui.validate():
            return
        self.c.focus_set()
        self.clicks.append(p)
        if len(self.clicks) == dict(plane=4, multi=self.count).get(self.mode, 2):
            pts, self.clicks = self.clicks, []
            self.run(
                self.mode,
                points=pts,
                mm=self.length.get(),
                label=self.name.get(),
                height_mm=self.height.get(),
            )
        self.draw()

    def reset(self, im, src):
        self.zoom = 1
        self.focus = None
        self.active = self.selected = self.info = None
        self.details.set("Select an item in the project tree.")
        self.features = []
        self.lens = ""
        self.cad = None
        self.last4 = {}
        self.im = im
        self.source = src
        self.ref = self.proposal = None
        self.rows = []
        self.clicks = []
        self.mode = "calibrate"
        self.tip.set("")

    def overlay(self, display=False):
        im = self.im.copy()
        panel4.annotate(self, im)

        def line(p, t, col):
            a, b = [tuple(map(round, v)) for v in p]
            cv2.line(im, a, b, col, max(1, im.shape[1] // 800))
            for v in (a, b):
                cv2.circle(im, v, max(4, im.shape[1] // 250), col, 2)
            if not display or t.endswith("?"):
                cv2.putText(im, t, (a[0], max(20, a[1] - 10)), 0, 0.65, col, 2)

        if self.ref and self.ref["method"] == "plane":
            cv2.polylines(im, [np.int32(self.ref["marks"])], True, (190, 235, 65), 3)
        if self.ref:
            line(self.ref["points"], str(self.ref["mm"]) + " mm", (190, 235, 65))
        smart5.paint(self, im)
        if self.proposal and not (self.info and "marks" in self.info):
            line(self.proposal, "10 mm?", (0, 200, 255))
        for i, m in enumerate(self.rows):
            line(m["points"], f"{i + 1}: {m['mm']:.2f} mm", (245, 180, 80))
        for mark in self.clicks + (self.ref or {}).get("marks", []):
            cv2.circle(im, tuple(map(round, mark)), 6, (0, 255, 255), -1)
        for f in self.rows + self.features:
            if self.selected and f.get("id") == self.selected:
                q = np.int32(f.get("roi", f.get("points")))
                cv2.rectangle(
                    im,
                    tuple(q.min(0) - 6),
                    tuple(q.max(0) + 6),
                    (120, 255, 120),
                    max(2, im.shape[1] // 600),
                )
        return im

    def draw(self):
        if self.im is None:
            return studio8.empty(self)
        h, w = self.im.shape[:2]
        W, H = self.c.winfo_width(), self.c.winfo_height()
        if min(W, H) < 2:
            return
        self.s = min(W / w, H / h) * self.zoom
        self.ui.sync()
        fx, fy = self.focus or (w / 2, h / 2)

        def offset(L, d, f):
            return (L - d) / 2 if d <= L else min(0, max(L - d, L / 2 - f * self.s))

        self.dx, self.dy = offset(W, w * self.s, fx), offset(H, h * self.s, fy)
        im = cv2.warpAffine(
            self.overlay(display=True),
            np.array([[self.s, 0, self.dx], [0, self.s, self.dy]]),
            (W, H),
            borderValue=(57, 43, 32),
        )
        self.photo = ImageTk.PhotoImage(Image.fromarray(im[:, :, ::-1]))
        self.c.delete("all")
        self.c.create_image(0, 0, anchor="nw", image=self.photo)
        studio8.markers(self)
        if self.cam and self.cam.ready:
            self.hints.draw(self.c, self.dx, self.dy, self.s * w, self.s * h)
        for j, pin in enumerate(
            self.book["views"].get(self.active, {}).get("pins", []), 1
        ):
            x, y = pin["point"]
            x = x * self.s + self.dx
            y = y * self.s + self.dy
            self.c.create_oval(x - 4, y - 4, x + 4, y + 4, fill="#ffe565")
            tag = self.c.create_text(
                x + 8,
                y - 8,
                text=f"N{j}  " + pin["text"],
                fill="#ffe565",
                anchor="sw",
                font=("Segoe UI", 10, "bold"),
                width=240,
            )
            self.c.tag_lower(
                self.c.create_rectangle(*self.c.bbox(tag), fill="#102234"), tag
            )
        self.note.set(
            (
                "Plane • 4 corners"
                if self.ref and self.ref["method"] == "plane"
                else f"{self.ref['px_mm']:.3f} px/mm" if self.ref else "Uncalibrated"
            )
            + "\n"
            + "\n".join(
                f"{m['label']}: {m['mm']:.2f} mm" + ("  !" if m.get("warnings") else "")
                for m in self.rows[-3:]
            )
        )

    def stop(self):
        if self.live_task is not None:
            self.r.after_cancel(self.live_task)
            self.live_task = None
        self.hints = None
        if self.cam is not None:
            self.cam.release()
            self.cam = None
        if self.writer is not None:
            writer, self.writer = self.writer, None
            writer.release()
            self.tip.set("Recording saved to " + self.source)

    def live(self):
        self.live_task = None
        if self.cam is None:
            return
        try:
            im, error = self.cam.frames.get_nowait()
        except queue.Empty:
            self.live_task = self.r.after(30, self.live)
            return
        if error:
            try:
                self.stop()
            except (OSError, ValueError, cv2.error) as exc:
                error = str(exc)
            self.ui.problem(error)
            return
        if not self.cam.ready:
            # A failed open must not replace an active project or its calibration.
            memory8.video_workspace(self)
            self.video = self.video_stamp = None
            self.frame = 0
            self.slider.config(to=0)
            self.reset(im, "webcam")
            self.cam.ready = True
            self.tip.set(
                self.ui.t(
                    "Đặt thước sát vật và giữ rõ các vạch.",
                    "Keep the ruler by the part with the marks in focus.",
                )
            )
            studio8.refresh(self)
        self.im = im
        hint = self.hints.update(im, "vi" if self.ui.vi else "en")
        if hint:
            self.tip.set(hint)
        self.draw()
        self.live_task = self.r.after(50, self.live)

    def act(
        self,
        k,
        points=None,
        path="",
        mm=10,
        label="",
        index=0,
        annotated=True,
        height_mm=0,
        options=None,
    ):
        if k == "region5" and not points:
            self.mode = k
            self.clicks = []
            self.tip.set(
                "Select opposite corners around the full ruler strip with at least three long centimetre marks."
            )
            return self.state()
        if k in ("scan5", "region5"):
            return smart5.scan(self, points, options or {})
        if k == "rectify5":
            return smart5.export(self)
        if k in (
            "fusion",
            "calibration",
            "quality",
            "circle",
            "ellipse",
            "line",
            "clear4",
            "compare",
            "stereo",
            "undistort",
        ):
            if k in ("circle", "ellipse", "line", "compare") and not points:
                self.clicks = []
                self.mode = "measure"
                self.draw()
                return self.state()
            return panel4.analyze(self, k, options, points, label)
        if k in ("multi3", "multi4", "multi5"):
            self.count = int(k[-1])
            k = "multi"
        if k == "mode":
            if label not in ("plane", "edge", "multi", "calibrate", "auto", "measure"):
                raise ValueError("mode")
            k = label
            self.length.set(str(mm))
            if height_mm:
                self.height.set(str(height_mm))
        if k == "language":
            if label not in ("vi", "en"):
                raise ValueError("Choose vi or en")
            if self.ui.vi != (label == "vi"):
                self.ui.change_language()
        elif k == "show":
            self.r.deiconify()
            self.r.lift()
        elif k == "hide":
            self.stop()
            self.r.withdraw()
        elif k == "guide":
            self.tip.set(label)
        elif k == "browse":
            f = filedialog.askopenfilename(
                filetypes=[
                    (
                        "Images and videos",
                        "*.jpg *.jpeg *.png *.bmp *.webp *.heic *.heif *.avi *.mp4 *.mov *.mkv",
                    )
                ]
            )
            if f:
                return self.act("load", path=f)
        elif k in ("load", "frame"):
            f = Path(path if k == "load" else self.video or "")
            if not f.is_absolute() or not f.is_file():
                raise ValueError("Select a local file.")
            video = None
            stamp = None
            n = 1
            if f.suffix.lower() in (".avi", ".mp4", ".mov", ".mkv"):
                video = str(f)
                stamp = studio_video.stamp(f)
                if k == "frame" and self.video_stamp != stamp:
                    raise ValueError(
                        "Video changed. Open it again before selecting frames."
                    )
                cap = cv2.VideoCapture(video)
                try:
                    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
                    if index < 0 or (n > 0 and index >= n):
                        raise ValueError("Frame outside video.")
                    if index and not cap.set(cv2.CAP_PROP_POS_FRAMES, index):
                        raise ValueError("Cannot seek to this frame.")
                    ok, im = cap.read()
                    if not ok:
                        raise ValueError("Cannot read image or frame.")
                finally:
                    cap.release()
            elif f.suffix.lower() in (
                ".jpg",
                ".jpeg",
                ".png",
                ".bmp",
                ".webp",
                ".heic",
                ".heif",
            ):
                index = 0
                im = vision4.read(f)
            else:
                raise ValueError("Unsupported format.")
            if im is None:
                raise ValueError("Cannot read image or frame.")
            self.stop()
            if video:
                memory8.video_workspace(self)
            self.video = video
            self.video_stamp = stamp
            self.frame = index
            self.slider.config(to=max(0, n - 1))
            self.slider.set(index)
            self.reset(im, str(f))
        elif k == "camera":
            self.stop()
            self.cam = studio_video.CameraSession(index)
            self.hints = self.cam.hints
            self.tip.set(
                self.ui.t(
                    "Đang kết nối camera. Nhấn Esc để dừng.",
                    "Connecting to camera. Press Esc to stop.",
                )
            )
            self.live_task = self.r.after(15, self.live)
        elif k == "record":
            if self.cam is None or self.writer is not None:
                raise ValueError("Open the camera first. Only one recording at a time.")
            if not self.cam.ready:
                raise ValueError(
                    self.ui.t("Chờ hình từ camera.", "Wait for a camera frame.")
                )
            self.writer = self.cam.record(self.im)
            self.source = str(self.writer.path)
            self.tip.set(
                self.ui.t(
                    "Không thu âm. Dừng quay rồi chọn phân tích.",
                    "Silent recording. Stop to analyze the video.",
                )
            )
        elif k in ("snap", "stop"):
            if k == "snap" and (self.cam is None or not self.cam.ready):
                raise ValueError("Open the camera first.")
            recorded = self.writer is not None
            if recorded and k == "snap":
                raise ValueError(
                    self.ui.t(
                        "Dừng quay trước khi chụp ảnh.",
                        "Stop recording before taking a photo.",
                    )
                )
            self.stop()
            if recorded and k == "stop":
                return self.act("load", path=self.source)
            if k == "snap":
                memory8.video_workspace(self)
                studio_video.studio_dir().mkdir(exist_ok=True, parents=True)
                f = studio_video.studio_dir() / (
                    "photo-" + str(time.time_ns()) + ".png"
                )
                cv2.imencode(".png", self.im)[1].tofile(f)
                self.reset(self.im, str(f))
            elif not recorded:
                self.tip.set("Camera off.")
        elif k in (
            "plane",
            "edge",
            "multi",
            "auto",
            "measure",
            "calibrate",
            "accept",
            "undo",
            "export",
        ):
            if self.cam is not None or self.im is None:
                raise ValueError("Capture or open an image first.")
            if k == "accept":
                if not self.proposal:
                    raise ValueError("No proposed anchors.")
                if self.info and "marks" in self.info:
                    return smart5.apply(self)
                return self.act("calibrate", points=self.proposal, mm=10, label="ticks")
            if k == "undo":
                if self.clicks:
                    self.clicks.pop()
                elif self.proposal:
                    self.proposal = None
                elif self.rows:
                    self.rows.pop()
                else:
                    self.ref = None
                    self.features = []
                    self.last4 = {}
            elif k == "export":
                if not (
                    self.ref or self.features or (self.cad and "result" in self.cad)
                ):
                    raise ValueError("Calibrate or analyze first.")
                base = (
                    studio_video.studio_dir() if self.book.get("video_workspace") else D
                )
                dest = base / "Projects" / str(time.time_ns())
                dest.mkdir(parents=True)
                for name, im in [("original", self.im), ("marked", self.overlay())]:
                    cv2.imencode(".png", im)[1].tofile(dest / (name + ".png"))
                f = dest / "dimensions.json"
                f.write_text(
                    json.dumps(self.state(), ensure_ascii=False, indent=2),
                    encoding="utf8",
                )
                self.tip.set("Saved " + str(f))
                return {"file": str(f)}
            elif not points:
                self.mode = k
                self.clicks = []
                self.proposal = None
                self.tip.set(
                    dict(
                        plane="Enter both side lengths. Pick four corners in order, starting along side 1.",
                        edge="Pick two high-contrast edges. Inspect the snapped line.",
                        multi=f"Pick {self.count} consecutive marks. Enter mm per interval. Results are projected along the ruler.",
                        auto="Include three printed cm labels. Verify the anchors are 10 mm apart.",
                        measure="Pick two endpoints.",
                        calibrate="Select ticks at the entered distance. Recalibration recomputes measurements.",
                    )[k]
                )
            else:
                h, w = self.im.shape[:2]
                a, b = points[0], points[-1]
                if k not in ("multi", "plane") and len(points) != 2:
                    raise ValueError("Two points required.")
                if (
                    not all(0 <= x < w and 0 <= y < h for x, y in points)
                    or math.dist(a, b) < 1
                ):
                    raise ValueError("Check coordinates.")
                self.clicks = []
                if k == "auto":
                    self.proposal = None
                    self.proposal, self.info = detect(self.im, a, b)
                    self.tip.set(
                        "Verify the yellow anchors are 10 mm apart using printed labels. Otherwise use three equally spaced marks."
                    )
                elif k in ("plane", "multi", "calibrate"):
                    mm = float(str(mm).replace(",", "."))
                    if not math.isfinite(mm) or mm <= 0:
                        raise ValueError("Spacing must be positive.")
                    newref = (
                        plane(points, mm, float(str(height_mm).replace(",", ".")))
                        if k == "plane"
                        else (
                            reference(points, mm)
                            if k == "multi"
                            else dict(
                                points=points,
                                mm=mm,
                                px_mm=math.dist(a, b) / mm,
                                method="ticks" if label == "ticks" else "manual",
                            )
                        )
                    )
                    rows = [
                        dict(
                            {
                                key: row[key]
                                for key in (
                                    "id",
                                    "label",
                                    "points",
                                    "edge_quality",
                                    "requested",
                                )
                                if key in row
                            },
                            **compute(row["points"], newref),
                        )
                        for row in self.rows
                    ]
                    self.ref = newref
                    self.rows = rows
                    self.features = []
                    self.last4 = {}
                    self.mode = "measure"
                    self.proposal = None
                    if k == "plane":
                        self.tip.set(
                            "Measure only in the reference plane. Check a separate known length."
                        )
                    elif k == "multi":
                        self.tip.set(
                            "Axial projection • "
                            + self.ref["model"]
                            + " • variation %.1f%% • " % self.ref["variation_pct"]
                            + (
                                "cross-check %.3f mm" % self.ref["loo_rmse_mm"]
                                if self.ref["loo_rmse_mm"] is not None
                                else "use 4–5 marks for cross-checking"
                            )
                        )
                    else:
                        self.tip.set("Calibrated. Pick endpoints in the same plane.")
                else:
                    if not self.ref:
                        raise ValueError("Select two calibration marks first.")
                    extra = {}
                    if k == "edge":
                        original = points
                        points, quality = snap(self.im, points)
                        extra = dict(requested=original, edge_quality=quality)
                    self.rows.append(
                        dict(
                            **extra,
                            label=label or "L" + str(len(self.rows) + 1),
                            points=points,
                            **compute(points, self.ref),
                        )
                    )
                    self.name.set("")
                    warnings = self.rows[-1].get("warnings", [])
                    names = dict(
                        off_axis="off axis, projection only",
                        outside_marks="outside anchors",
                        outside_plane="outside frame",
                        far_from_ruler="far from ruler",
                        scale_drift="scale varies",
                        only_three_marks="only three marks",
                    )
                    names["outside_marks"] = "outside anchors, remeasure"
                    self.tip.set(
                        ("Along ruler • " if self.ref["method"] == "multi" else "")
                        + ("Check edge • " if extra else "")
                        + f"{self.rows[-1]['mm']:.2f} mm   "
                        + ", ".join(names.get(w, w) for w in warnings)
                    )
        elif k == "preview":
            if self.im is None:
                raise ValueError("No image")
            im = self.overlay() if annotated else self.im
            if max(im.shape) > 1600:
                s = 1600 / max(im.shape)
                im = cv2.resize(im, None, fx=s, fy=s)
            return dict(jpg=base64.b64encode(cv2.imencode(".jpg", im)[1]).decode())
        elif k != "status":
            raise ValueError("Unknown action")
        if k != "status":
            self.draw()
        return self.state()

    def state(self):
        return dict(
            version=8,
            busy=self.busy,
            features=self.features,
            lens=self.lens,
            last_analysis=self.last4,
            cad=(self.cad or {}).get("result"),
            source=self.source,
            frame=self.frame,
            last_frame=int(self.slider["to"]),
            camera=self.cam is not None,
            camera_ready=bool(self.cam and self.cam.ready),
            recording=self.writer is not None,
            mode=self.mode,
            size=list(self.im.shape[1::-1]) if self.im is not None else None,
            proposal=self.proposal,
            diagnostics=self.info if self.proposal else None,
            reference=self.ref,
            measurements=self.rows,
            instruction=self.tip.get(),
            language="vi" if self.ui.vi else "en",
            display_hint=studio8.friendly(self.tip.get(), self.ui.vi),
            limits="multi=axial projection, plane=rectified plane, others=uniform scale. Lens corrected only when lens is set. No automatic depth correction. Fit residuals are not physical uncertainty.",
        )


def main():
    if sys.platform == "win32":
        import ctypes

        win = ctypes.windll
        win.shell32.SetCurrentProcessExplicitAppUserModelID("Argoptes.Studio")
        if (
            getattr(sys, "frozen", False)
            and win.kernel32.GetConsoleProcessList((ctypes.c_ulong * 2)(), 2) == 1
        ):
            win.user32.ShowWindow(win.kernel32.GetConsoleWindow(), 0)
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        sock.bind(addr)
    except OSError:
        call("show")
        return
    token = secrets.token_hex(32)
    key.write_text(token)
    sock.listen()
    root = tk.Tk()
    app = App(root)
    jobs = queue.Queue()

    def listen():
        while True:
            conn, _ = sock.accept()
            with conn:
                try:
                    conn.settimeout(3)
                    t, k, args = json.loads(conn.makefile("rb").readline(65536))
                    if not secrets.compare_digest(t, token):
                        continue
                    out = queue.Queue()
                    jobs.put((k, args, out))
                    conn.sendall(json.dumps(out.get(timeout=300)).encode() + b"\n")
                except Exception:
                    continue

    def pump():
        if not jobs.empty():
            k, args, out = jobs.get()
            if k in ("calibration", "stereo"):
                panel4.background(app, k, args.get("options") or {}, out)
            else:
                out.put(app.run(k, **args))
        root.after(40, pump)

    threading.Thread(target=listen, daemon=True).start()
    pump()
    root.mainloop()


if __name__ == "__main__":
    main()
