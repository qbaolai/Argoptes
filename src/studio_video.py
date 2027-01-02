"""Local video capture and background analysis for Studio."""

import queue
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import cv2 as cv

import video_frames

_PHASE_EN = {
    "Kiểm tra nguồn": "Checking source files",
    "Theo dõi vật và chuẩn": "Tracking items and references",
    "Cắt đoạn và lưu ảnh gốc": "Saving clips and source frames",
    "Đo hình học và kiểm tra chuyển động": "Measuring outlines and checking motion",
    "Lập báo cáo kiểm tra": "Creating the review",
    "Đối chiếu hai báo cáo": "Comparing two reports",
    "Hoàn tất": "Complete",
}


def studio_dir():
    return video_frames.ROOT / "Studio"


def stamp(path):
    """Cheap change detector for preview navigation, not evidence validation."""
    stat = Path(path).stat()
    return [stat.st_size, stat.st_mtime_ns]


class CameraSession:
    """Keep blocking driver calls off Tk. Only preview frames may be dropped."""

    def __init__(self, index):
        self.ready = False
        self.hints = LiveHints()
        self.stopped = threading.Event()
        self.frames = queue.Queue(maxsize=1)
        self.lock = threading.Lock()
        self.writer = None
        self.thread = threading.Thread(target=self._capture, args=(index,), daemon=True)
        self.thread.start()

    def _post(self, value):
        try:
            self.frames.get_nowait()
        except queue.Empty:
            pass
        self.frames.put_nowait(value)

    def _capture(self, index):
        camera = None
        try:
            camera = cv.VideoCapture(index, cv.CAP_DSHOW)
            if not camera.isOpened():
                raise OSError("Cannot open camera.")
            while not self.stopped.is_set():
                ok, image = camera.read()
                read_ns = time.perf_counter_ns()
                if self.stopped.is_set():
                    break
                if not ok or image is None:
                    raise OSError("Cannot read webcam")
                # Never hold the writer lock across a potentially blocked read.
                with self.lock:
                    if self.writer and read_ns >= self.record_from:
                        self.writer.write(image, read_ns)
                self._post((image, None))
        except Exception as exc:  # noqa: BLE001 - surface backend failures on Tk
            self._post((None, str(exc) or "Cannot read webcam"))
        finally:
            if camera is not None:
                camera.release()

    def record(self, image):
        with self.lock:
            self.writer = Recording(image)
            self.hints.restart()
            self.record_from = time.perf_counter_ns()
            return self.writer

    def release(self):
        self.stopped.set()
        with self.lock:
            self.writer = None
        # A driver can hang in open/read. Its thread retains only this session
        # and releases its own device on return, never the next session's device.
        self.thread.join(timeout=0.06)


class Recording:
    """Preserve host read-completion times independently of AVI playback FPS."""

    def __init__(self, image):
        folder = studio_dir()
        folder.mkdir(exist_ok=True, parents=True)
        self.path = folder / f"capture-{time.time_ns()}.avi"
        self.sidecar = Path(str(self.path) + ".timestamps.csv")
        self.temp = self.sidecar.with_suffix(".csv.part")
        self.size = image.shape[1::-1]
        self.writer = cv.VideoWriter(
            str(self.path), cv.VideoWriter_fourcc(*"MJPG"), 15, self.size
        )
        self.origin = None
        self.count = 0
        try:
            if not self.writer.isOpened():
                raise OSError("Recording failed")
            self.clock = self.temp.open("x", encoding="ascii", newline="")
            self.clock.write("frame,elapsed_ns\n")
        except Exception:
            self.writer.release()
            raise

    def write(self, frame, read_ns):
        if frame.shape[1::-1] != self.size:
            raise ValueError("Camera resolution changed. Start a new recording.")
        if self.origin is None:
            self.origin = read_ns
        self.writer.write(frame)
        self.clock.write(f"{self.count},{read_ns - self.origin}\n")
        self.count += 1

    def release(self):
        try:
            self.writer.release()
        finally:
            self.clock.close()
        if not self.count:
            self.temp.unlink(missing_ok=True)
            self.path.unlink(missing_ok=True)
            raise ValueError("No frames recorded. Wait for a preview before stopping.")
        self.temp.replace(self.sidecar)


class LiveHints:
    """At most one small image in flight. Never touch Tk from a worker."""

    def __init__(self):
        self.pending = None
        self.restart()

    def restart(self):
        # A preview is not part of the saved recording. Let any outstanding
        # worker finish, but discard its observations when the session changes.
        self.session = object()
        self.guide = None
        self.next_check = 0
        self.overlay = None

    def draw(self, canvas, x, y, width, height):
        # These delayed hints belong only on the live canvas, never on evidence.
        if not self.overlay or time.monotonic() - self.overlay[0] > 0.45:
            return
        for l, t, r, b in self.overlay[1]:
            canvas.create_rectangle(
                x + width * l,
                y + height * t,
                x + width * r,
                y + height * b,
                outline="#5EEAD4",
                width=2,
                dash=(6, 3),
                tags="live-object",
            )
        for u, v in self.overlay[2]:
            a, b = x + width * u, y + height * v
            canvas.create_oval(
                a - 3,
                b - 3,
                a + 3,
                b + 3,
                outline="#FACC15",
                width=2,
                tags="live-reference",
            )

    def update(self, frame, language):
        if self.pending is not None:
            try:
                lang, session, started, guide, hint = self.pending.get_nowait()
            except queue.Empty:
                return None
            self.pending = None
            if session is self.session:
                self.guide = guide
            if session is self.session and lang == language:
                if isinstance(hint, tuple):
                    message, boxes, markers = hint
                    self.overlay = (started, boxes, markers)
                    return message
                self.overlay = None
                return hint
        now = time.monotonic()
        if now < self.next_check:
            return None
        self.next_check = now + 0.32
        session, previous = self.session, self.guide
        result = self.pending = queue.Queue(maxsize=1)
        scale = 960 / max(frame.shape[:2])
        preview = (
            cv.resize(frame, None, fx=scale, fy=scale, interpolation=cv.INTER_AREA)
            if scale < 1
            else frame.copy()
        )

        def check():
            guide = previous
            try:
                import video_twin

                if guide is None:
                    guide = (
                        video_twin.CaptureGuide().guide
                        if hasattr(video_twin, "CaptureGuide")
                        else video_twin.live_guide
                    )
                hint = guide(preview, lang=language)
            except Exception:  # noqa: BLE001 - bad preview data must not stop recording
                guide = None
                hint = (
                    "Chưa đọc được mốc chuẩn. Giữ rõ cả vật và thước."
                    if language == "vi"
                    else "Keep the part and reference in view."
                )
            result.put((language, session, now, guide, hint))

        threading.Thread(target=check, daemon=True).start()
        return None


def prepare(paths, permit_copy, cancel, progress, clock=None):
    """Stage only user-selected external files in a fresh local directory."""
    root = video_frames.ROOT.parent.resolve()
    files = [Path(p).resolve(strict=True) for p in paths]
    outside = list(dict.fromkeys(p for p in files if not p.is_relative_to(root)))
    if not outside:
        return list(map(str, files))
    if not permit_copy:
        raise ValueError("Select files in " + str(root))
    base = studio_dir()
    base.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="import-", dir=base))
    targets = [(p, folder / f"{i:04}-{p.name}") for i, p in enumerate(outside)]
    if clock is not None:
        targets.append((clock, Path(str(targets[0][1]) + ".timestamps.csv")))
    total = sum(p.stat().st_size for p, _ in targets)
    done = 0
    copied = {}
    try:
        for src, dst in targets:
            before = stamp(src)
            with src.open("rb") as source, dst.open("xb") as target:
                copied[src] = dst
                while chunk := source.read(4 * 1024 * 1024):
                    if cancel.is_set():
                        raise InterruptedError
                    target.write(chunk)
                    done += len(chunk)
                    progress(done / max(1, total))
            if before != stamp(src) or dst.stat().st_size != before[0]:
                raise OSError("Source changed during import. Try again.")
        if cancel.is_set():
            raise InterruptedError
    except Exception:
        for dest in copied.values():
            dest.unlink(missing_ok=True)
        folder.rmdir()
        raise
    return [str(copied.get(p, p)) for p in files]


class VideoPanel:
    """One local analysis job. Closing while busy asks it to stop first."""

    def __init__(self, ui):
        from studio8 import INK, MINT, PALE, SUB, TEAL, TEXT, button, frame, label

        self.ui = ui
        t = self.t = ui.t
        self.result = None
        self.cancel = None
        self.paths = []
        win = self.win = tk.Toplevel(ui.r)
        win.title(t("Phân tích video và ảnh", "Video and photo analysis"))
        win.transient(ui.r)
        win.configure(bg=PALE)
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda _: self.close())
        header = frame(win, INK)
        header.pack(fill="x")
        label(
            header,
            t(
                "Tách sản phẩm và kiểm tra số đo",
                "Separate products and review measurements",
            ),
            "white",
            15,
            True,
        ).pack(anchor="w", padx=20, pady=(15, 5))
        label(
            header,
            t(
                "Chọn một video hoặc một loạt ảnh theo thứ tự chụp.",
                "Choose a video or a sequence of photos in capture order.",
            ),
            "#c4d4dd",
        ).pack(anchor="w", padx=20, pady=(0, 16))
        body = frame(win)
        body.pack(padx=14, pady=14, fill="both", expand=True)
        controls = frame(body)
        controls.pack(anchor="w", padx=13, pady=(16, 6))
        self.sources = [
            button(
                controls, t("Chọn video…", "Choose video…"), lambda: self.pick("path")
            ),
            button(
                controls, t("Chọn ảnh…", "Choose photos…"), lambda: self.pick("photos")
            ),
            button(
                controls,
                t("Nạp chỉnh sửa…", "Load edits…"),
                lambda: self.pick("revision"),
            ),
            button(
                controls, t("So báo cáo…", "Compare…"), lambda: self.pick("compare")
            ),
        ]
        self.selection = label(
            body,
            t("Chưa chọn tệp", "No files selected"),
            TEXT,
            11,
            True,
            wraplength=510,
        )
        self.selection.pack(anchor="w", padx=16, pady=8)
        self.verified = tk.BooleanVar(win, False)
        self.print_verified = tk.BooleanVar(win, False)

        def checkbox(text, variable):
            control = tk.Checkbutton(
                body,
                text=text,
                variable=variable,
                anchor="w",
                bg="white",
                fg=TEXT,
                activebackground="white",
                wraplength=500,
                justify="left",
                font=("Segoe UI", 10),
            )
            control.pack(anchor="w", padx=12, pady=(4, 2))
            return control

        self.bars = checkbox(
            t(
                "Tôi đã đo và xác nhận cả hai thanh 100 mm trên bản in C01.",
                "I measured and verified both 100 mm bars on the C01 print.",
            ),
            self.print_verified,
        )
        self.plane = checkbox(
            t(
                "Tất cả biên dạng cần đo nằm cùng mặt phẳng với bảng C01.",
                "All measured outlines lie on the C01 plane.",
            ),
            self.verified,
        )
        self.help = label(body, "", SUB, wraplength=510)
        self.help.pack(anchor="w", padx=16, pady=(2, 8))
        tags = frame(body)
        tags.pack(fill="x", padx=16, pady=(0, 12))
        label(
            tags,
            t(
                "Mã ArUco riêng dán lên từng vật (tùy chọn) · 35–49",
                "Unique ArUco tags on the items (optional) · 35–49",
            ),
            TEXT,
            9,
            wraplength=352,
        ).pack(side="left")
        self.tags = ttk.Entry(tags, width=18)
        self.tags.pack(side="right")
        self.status = label(body, "", TEAL, wraplength=510)
        self.status.pack(anchor="w", padx=16, pady=(0, 5))
        self.bar = ttk.Progressbar(body, maximum=1, length=510)
        self.bar.pack(fill="x", padx=16, pady=(0, 16))
        footer = frame(win, PALE)
        footer.pack(side="bottom", fill="x", padx=14, pady=(0, 14))
        self.start = button(
            footer, t("Phân tích", "Analyze"), self.launch, True, side="right"
        )
        self.stop = button(footer, t("Đóng", "Close"), self.close, side="right", padx=8)
        self.review = button(footer, t("Mở báo cáo", "Open review"), self.show_result)
        self.review.config(bg=MINT)
        self.review.pack_forget()
        self.choose("path", [ui.a.video] if ui.a.video else [])
        win.update_idletasks()
        win.geometry(
            f"+{max(0, ui.r.winfo_rootx() + (ui.r.winfo_width() - win.winfo_width()) // 2)}"
            f"+{max(0, ui.r.winfo_rooty() + (ui.r.winfo_height() - win.winfo_height()) // 2)}"
        )
        win.grab_set()
        win.focus_set()

    def choose(self, mode, paths):
        self.mode, self.paths = mode, list(paths)
        t = self.t
        self.verified.set(False)
        self.print_verified.set(False)
        self.result = None
        self.review.pack_forget()
        self.bar["value"] = 0
        self.status.config(
            text=t(
                "Xử lý trên máy. Tệp gốc được giữ nguyên.",
                "Processed locally. Originals stay unchanged.",
            )
        )
        if paths:
            name = Path(paths[0]).name
            if mode == "compare":
                name = "  ↔  ".join(
                    Path(p).parent.name
                    if Path(p).name == "evidence.json"
                    else Path(p).name
                    for p in paths
                )
            elif len(paths) > 1:
                name += f"   + {len(paths) - 1}"
            self.selection.config(text=name)
        edit = mode in ("revision", "compare")
        self.tags.config(state="normal")
        self.tags.delete(0, "end")
        if edit:
            self.tags.config(state="disabled")
        self.bars.config(state="disabled" if edit else "normal")
        self.plane.config(state="disabled" if edit else "normal")
        self.help.config(
            text=t(
                "So sánh biên và góc nhìn. Cần kiểm tra cùng vật và trạng thái.",
                "Compare silhouettes and viewpoints. Verify the item and its state.",
            )
            if mode == "compare"
            else t(
                "Dùng tệp JSON đã xuất từ báo cáo. Kết quả mới được lưu riêng.",
                "Use the edits JSON from the review. Results are saved separately.",
            )
            if edit
            else t(
                "Bỏ trống nếu chưa chắc. Chi tiết nhô lên khỏi bảng cần kiểm tra riêng.",
                "Leave unchecked when unsure. Raised features need separate verification.",
            )
        )
        self.start.config(
            state="normal" if paths else "disabled",
            text=(
                t("Đối chiếu", "Compare")
                if mode == "compare"
                else t("Áp dụng", "Apply edits")
                if edit
                else t("Phân tích", "Analyze")
            ),
        )

    def pick(self, mode):
        t = self.t
        if mode == "compare":
            paths = []
            for side in ("A", "B"):
                path = filedialog.askopenfilename(
                    parent=self.win,
                    title=t(
                        f"Chọn evidence.json của báo cáo {side}",
                        f"Choose evidence.json for report {side}",
                    ),
                    initialdir=str(video_frames.ROOT),
                    filetypes=[("Argoptes", "*.json")],
                )
                if not path:
                    return
                paths.append(path)
            self.choose(mode, paths)
            return
        types = {
            "path": ("Video", "*.avi *.mp4 *.mov *.mkv"),
            "photos": (
                t("Ảnh", "Photos"),
                "*.heic *.heif *.jpg *.jpeg *.png *.bmp *.webp",
            ),
            "revision": (t("Chỉnh sửa", "Edits"), "*.json"),
        }
        kwargs = {"parent": self.win, "filetypes": [types[mode]]}
        if mode == "photos":
            paths = filedialog.askopenfilenames(**kwargs)
        else:
            path = filedialog.askopenfilename(**kwargs)
            paths = [path] if path else []
        if paths:
            self.choose(mode, paths)

    def show_result(self):
        if self.result:
            self.ui.reveal(self.result["review"])

    def close(self):
        if self.cancel is not None:
            self.cancel.set()
            self.stop.config(state="disabled")
            self.status.config(text=self.t("Đang dừng…", "Stopping…"))
            return
        self.win.destroy()
        self.ui.video_panel = None

    def launch(self):
        if self.cancel is not None or not self.paths:
            return
        t = self.t
        try:
            tags = [int(x) for x in self.tags.get().replace(",", " ").split()]
            if len(set(tags)) != len(tags) or not all(35 <= x <= 49 for x in tags):
                raise ValueError
        except ValueError:
            self.status.config(
                text=t(
                    "Nhập các mã riêng từ 35 đến 49, ví dụ 42, 43. Bỏ trống nếu không dán mã.",
                    "Enter unique IDs from 35 to 49, for example 42, 43. Leave blank for untagged items.",
                )
            )
            self.tags.focus_set()
            return
        root = video_frames.ROOT.parent.resolve()
        external = any(not Path(p).resolve().is_relative_to(root) for p in self.paths)
        if external and self.mode == "compare":
            self.status.config(
                text=t(
                    "Hãy chọn hai báo cáo trong thư mục media.",
                    "Choose two reports inside the media folder.",
                )
            )
            return
        clock = None
        if external and self.mode == "path":
            adjacent = Path(str(self.paths[0]) + ".timestamps.csv")
            if adjacent.is_file() and not adjacent.is_symlink():
                clock = adjacent
        extra = (
            t("\nKèm bảng thời gian ", "\nIncluding timestamps ") + clock.name
            if clock
            else ""
        )
        if external and not messagebox.askyesno(
            t("Chép tệp vào thư mục làm việc", "Copy to the media folder"),
            t(
                f"Chép tệp đã chọn từ ngoài thư mục làm việc vào đây để phân tích?\n{studio_dir()}",
                f"Copy selected files outside the media folder here for analysis?\n{studio_dir()}",
            )
            + extra,
            parent=self.win,
        ):
            return
        for widget in [*self.sources, self.bars, self.plane, self.tags, self.start]:
            widget.config(state="disabled")
        self.stop.config(text=t("Hủy", "Cancel"))
        self.result = None
        self.review.pack_forget()
        self.bar["value"] = 0
        self.latest = (0, t("Đang chuẩn bị…", "Preparing…"))
        self.status.config(text=self.latest[1])
        cancel = self.cancel = threading.Event()
        self.done = queue.Queue(maxsize=1)
        paths, mode, verified = self.paths, self.mode, self.verified.get()
        printed = self.print_verified.get()
        copy_label = t("Đang chép tệp…", "Copying files…")

        def worker():
            try:
                import video_twin

                def copying(fraction):
                    self.latest = (0.2 * fraction, copy_label)

                def progress(fraction, text):
                    self.latest = (
                        (0.2 + 0.8 * fraction) if external else fraction,
                        text,
                    )

                if mode == "compare":
                    from video_compare import compare

                    result = compare(
                        {"left": paths[0], "right": paths[1]}, progress, cancel
                    )
                    self.done.put((result, None))
                    return
                sources = prepare(paths, external, cancel, copying, clock)
                if cancel.is_set():
                    raise InterruptedError
                options = {mode: sources if mode == "photos" else sources[0]}
                if mode != "revision":
                    options.update(
                        board="C01", print_verified=printed, verified_plane=verified
                    )
                    if tags:
                        options["identity_tags"] = tags
                result = video_twin.analyze(options, progress=progress, cancel=cancel)
                self.done.put((result, None))
            except Exception as exc:  # noqa: BLE001 - deliver worker errors to the UI
                self.done.put((None, str(exc) or type(exc).__name__))

        threading.Thread(target=worker, daemon=True).start()
        self.poll()

    def poll(self):
        t = self.t
        try:
            result, error = self.done.get_nowait()
        except queue.Empty:
            if not self.cancel.is_set():
                fraction, text = self.latest
                self.bar["value"] = fraction
                self.status.config(text=t(text, _PHASE_EN.get(text, text)))
            self.win.after(100, self.poll)
            return
        stopped = self.cancel.is_set()
        self.cancel = None
        for widget in [*self.sources, self.start]:
            widget.config(state="normal")
        if self.mode not in ("revision", "compare"):
            self.tags.config(state="normal")
            self.bars.config(state="normal")
            self.plane.config(state="normal")
        self.stop.config(text=t("Đóng", "Close"), state="normal")
        if stopped and not result:
            self.status.config(text=t("Đã hủy phân tích.", "Analysis cancelled."))
        elif error:
            self.status.config(
                text=t("Không thể phân tích. ", "Analysis failed. ") + error
            )
        else:
            self.result = result
            self.ui.video_review = result["review"]
            if result.get("action") == "twin_compare":
                self.bar["value"] = 1
                n = len(result["pairs"])
                self.status.config(
                    text=t(
                        f"Có {n} cặp để xem lại. Kiểm tra cùng vật và tư thế.",
                        f"Review {n} pairs. Check identity and pose.",
                    )
                )
                self.review.pack(side="left")
                return
            n = len(result["products"])
            self.bar["value"] = 1
            text = (
                t(
                    f"Hãy kiểm tra {n} nhóm trong báo cáo. Nếu cần sửa, xuất tệp JSON rồi chọn Nạp chỉnh sửa.",
                    f"Review the proposed groups ({n}). For corrections, export edits as JSON and choose Load edits.",
                )
                if n
                else t(
                    "Chưa tách được vật. Thử đặt từng vật trên nền tương phản và giữ yên vài giây.",
                    "No item isolated. Try a contrasting background and pause on each item for a few seconds.",
                )
            )
            self.status.config(text=text)
            self.review.pack(side="left")


def open_panel(ui):
    if ui.video_panel is not None:
        ui.video_panel.win.lift()
    elif ui.a.cam is not None:
        ui.a.tip.set(
            ui.t("Dừng quay trước khi phân tích.", "Stop the camera before analysis.")
        )
    else:
        ui.video_panel = VideoPanel(ui)
