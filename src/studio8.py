"""Bilingual desktop controls. Keep project data and API messages language neutral."""

import json
import locale
import math
import os
from pathlib import Path
import queue
import sys
import threading
import tkinter as tk
from tkinter import ttk, simpledialog, filedialog, messagebox

from locations import ASSETS, DATA
import memory8 as mem
import panel4
import studio_video
from studio_hints import friendly, warning

INK = "#132537"
TEXT = "#1b3344"
SUB = "#506677"
LINE = "#d9e3e8"
WHITE = "#ffffff"
MINT = "#ddf5ee"
TEAL = "#006e63"
PALE = "#f2f6f8"
GOLD = "#ffbe55"
PREF = DATA / "studio-language.txt"
ROOT = (
    Path(sys.executable).parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parents[1]
)
REF = ("calibrate", "plane", "multi", "region5", "auto")
SHAPES = ("circle", "line", "ellipse", "profile", "compare")


def language():
    try:
        return PREF.read_text("utf8").strip() == "vi"
    except (OSError, UnicodeError):
        return (locale.getlocale()[0] or "").lower().startswith("vi")


def sample():
    """Execute the same offline example used by the CLI, independent of cwd."""
    import eyes11

    job = json.loads((ROOT / "docs/ring/example.json").read_text("utf8"))
    for capture in job["captures"]:
        for view in capture["views"]:
            view["path"] = str(ROOT / view["path"])
    job["brief_only"] = False
    return eyes11.run("pattern", job)["review_path"]


def frame(parent, bg=WHITE, **kw):
    return tk.Frame(parent, bg=bg, **kw)


def label(parent, text="", fg=TEXT, size=10, bold=False, **kw):
    return tk.Label(
        parent,
        text=text,
        bg=parent["bg"],
        fg=fg,
        font=("Segoe UI", size, "bold" if bold else "normal"),
        justify="left",
        anchor="w",
        **kw,
    )


def button(parent, text, command, primary=False, **kw):
    dark = parent["bg"] == INK
    bg = TEAL if primary else "#253e52" if dark else PALE
    over = "#00594f" if primary else "#37566b" if dark else "#dceae9"
    fg = WHITE if dark or primary else TEXT
    b = tk.Button(
        parent,
        text=text,
        command=command,
        relief="flat",
        bd=0,
        padx=9,
        pady=6,
        cursor="hand2",
        font=("Segoe UI", 10, "bold" if primary else "normal"),
        bg=bg,
        fg=fg,
        disabledforeground="#8999a5",
        activebackground=over,
        activeforeground=fg,
    )
    b.bind(
        "<Enter>", lambda e: b.configure(bg=over) if b["state"] != "disabled" else None
    )
    b.bind("<Leave>", lambda e: b.configure(bg=getattr(b, "rest", bg)))
    b.pack(**(kw or dict(side="left", padx=3)))
    return b


def menu(parent, title, items):
    b = tk.Menubutton(
        parent,
        text=title + "  ▾",
        bg=INK,
        fg=WHITE,
        activebackground="#315169",
        activeforeground=WHITE,
        cursor="hand2",
        padx=10,
        pady=7,
        font=("Segoe UI", 10),
    )
    m = tk.Menu(b, tearoff=False, font=("Segoe UI", 10))
    for item in items:
        if item:
            m.add_command(
                label=item[0],
                command=item[1],
                accelerator=item[2] if len(item) > 2 else "",
            )
        else:
            m.add_separator()
    b.config(menu=m)
    b.pack(side="left", padx=1)


def setup(a):
    a.book = mem.fresh()
    mem.ROOT.mkdir(parents=True, exist_ok=True)
    a.active = a.selected = None
    a.details = tk.StringVar()
    a.ui = Studio(a)
    a.ui.layout()
    a.ui.check()


class Studio:
    def __init__(self, a):
        self.a = a
        self.vi = language()
        self.signature = None
        self.demo = None
        self.show_tree = None
        self.error = None
        self.video_panel = self.video_review = None
        r = self.r = a.r
        r.title("Argoptes  •  Studio    |    1.0 RC.19")
        r.geometry(
            f"{min(1440,r.winfo_screenwidth()-36)}x{min(900,r.winfo_screenheight()-102)}+14+14"
        )
        r.minsize(890, 550)
        r.iconbitmap(str(ASSETS / "argoptes.ico"))
        a.brand = tk.PhotoImage(file=str(ASSETS / "mark32.png"))
        s = ttk.Style(r)
        s.theme_use("clam")
        s.configure(
            "Vision.Treeview",
            background=WHITE,
            fieldbackground=WHITE,
            foreground=TEXT,
            borderwidth=0,
            rowheight=32,
            font=("Segoe UI", 10),
            bordercolor=WHITE,
            lightcolor=WHITE,
            darkcolor=WHITE,
        )
        s.map(
            "Vision.Treeview",
            background=[("selected", MINT)],
            foreground=[("selected", TEAL)],
        )
        s.configure(
            "Vertical.TScrollbar",
            troughcolor=WHITE,
            background=LINE,
            arrowcolor=SUB,
            bordercolor=WHITE,
            lightcolor=WHITE,
            darkcolor=WHITE,
            arrowsize=12,
        )
        a.tip.trace_add("write", lambda *_: self.message())
        for shortcut, fn in [
            ("Control-o", self.add),
            ("Control-s", lambda: self.task("save")),
            ("Control-r", self.review),
            ("Control-z", self.undo),
            ("Escape", self.cancel),
        ]:
            r.bind("<" + shortcut + ">", lambda e, fn=fn: fn())
        r.bind("<MouseWheel>", self.scroll, add="+")

    def t(self, vi, en):
        return vi if self.vi else en

    def task(self, k, **o):
        return self.a.run("workspace", label=k, options=o)

    def change_language(self):
        index, last = self.a.slider.get(), self.a.slider["to"]
        self.vi = not self.vi
        try:
            PREF.write_text("vi" if self.vi else "en", encoding="utf8")
        except OSError as exc:
            self.a.tip.set(str(exc))
        for pane in self.panes:
            pane.destroy()
        self.layout()
        if self.a.video:
            self.a.slider.config(to=last)
            self.a.slider.set(index)
            refresh(self.a)
        self.a.draw()

    def layout(self):
        t, a, r = self.t, self.a, self.r
        self.signature = None
        top = frame(r, INK)
        top.pack(fill="x")
        label(top, image=a.brand).pack(side="left", padx=(15, 4), pady=10)
        label(top, "Argoptes", WHITE, 15, True).pack(side="left", padx=(0, 14))
        menu(
            top,
            t("Dự án", "Project"),
            [
                (t("Tạo dự án…", "New project…"), self.new),
                (t("Mở dự án…", "Open project…"), self.open_project),
                (t("Thêm ảnh…", "Add images…"), self.add, "Ctrl+O"),
                (t("Mở một tệp…", "Open media…"), lambda: a.run("browse")),
                (t("Lưu dự án", "Save project"), lambda: self.task("save"), "Ctrl+S"),
                None,
                (
                    t("Mở thư mục dự án", "Show projects"),
                    lambda: self.reveal(mem.directory(a).parent),
                ),
            ],
        )
        tools = [
            (
                t("Kiểm tra chất lượng ảnh", "Check photo quality"),
                lambda: self.tool("quality"),
            ),
            (
                t("Tìm hai vạch trong vùng", "Find two ticks in region"),
                lambda: self.mode("auto"),
            ),
            (t("Xuất ảnh đã nắn", "Export rectified image"), lambda: a.run("rectify5")),
            (
                t("Gộp số đo JSON…", "Combine JSON measurements…"),
                lambda: self.tool("fusion"),
            ),
            None,
        ]
        tools += [
            (t(vi, en), lambda k=k: self.tool(k))
            for vi, en, k in [
                ("Hiệu chuẩn camera…", "Calibrate camera…", "calibration"),
                ("Khử méo ảnh…", "Undistort image…", "undistort"),
                ("So STL từ trước…", "Overlay STL · front…", "front"),
                ("So STL từ cạnh…", "Overlay STL · side…", "side"),
                ("So STL từ đầu…", "Overlay STL · end…", "end"),
                ("Dựng mây điểm từ ảnh đôi…", "Stereo pair to PLY…", "stereo"),
                ("Thư mục kết quả", "Results folder", "folder"),
            ]
        ]
        tools += [
            None,
            (t("Xóa hình học trong ảnh…", "Clear geometry in view…"), self.clear),
            (t("Chạy ví dụ 3 ảnh", "Run three-view example"), self.example),
        ]
        menu(top, t("Công cụ", "Tools"), tools)
        menu(
            top,
            "Video",
            [
                (
                    t("Phân tích video và ảnh…", "Analyze video and photos…"),
                    self.analyze_video,
                ),
                (
                    t("Mở báo cáo video gần nhất", "Open last video review"),
                    self.last_video_review,
                ),
                None,
            ]
            + [
                (t(vi, en), lambda k=k: a.run(k))
                for vi, en, k in [
                    ("Mở camera", "Open camera", "camera"),
                    ("Chụp ảnh", "Snap photo", "snap"),
                    ("Ghi hình", "Record", "record"),
                    ("Dừng", "Stop", "stop"),
                ]
            ],
        )
        right = frame(top, INK)
        right.pack(side="right", padx=12)
        button(right, "EN" if self.vi else "VI", self.change_language)
        menu(
            right,
            t("Báo cáo", "Review"),
            [
                (t("Xem ảnh và số đo", "Review measurements"), self.review, "Ctrl+R"),
                (t("Xuất báo cáo ZIP", "Export review ZIP"), lambda: self.review(True)),
                (t("Ảnh đã đo và JSON", "Marked image and JSON"), self.export_image),
                None,
                (
                    t("Ghim chú thích", "Pin note"),
                    lambda: a.tip.set("Shift-click the image to pin a note."),
                    "Shift+Click",
                ),
                (
                    t("Gỡ ghim cuối", "Remove last pin"),
                    lambda: self.task("annotate", items=[dict(pop=True)]),
                ),
            ],
        )
        button(right, t("+  Thêm ảnh", "+  Add images"), self.add, True)
        a.project = label(top, fg="#aec2d2", size=9)
        a.project.pack(side="left", fill="x", expand=True, padx=12)
        bottom = frame(r, INK)
        bottom.pack(side="bottom", fill="x")
        a.status = label(bottom, fg="#bdebdc", size=9)
        a.status.pack(side="left", padx=14, pady=6)
        label(
            bottom,
            t(
                "Lăn để thu phóng    ·    Kéo chuột giữa để di chuyển    ·    Esc để bỏ chọn",
                "Scroll to zoom    ·    Middle-drag to pan    ·    Esc to cancel",
            ),
            "#c4d4dd",
            9,
        ).pack(side="right", padx=14)
        body = self.body = frame(r, LINE)
        body.pack(fill="both", expand=True)
        self.panes = (top, bottom, body)
        body.rowconfigure(1, weight=1)
        body.columnconfigure(1, weight=1)
        self.bar = bar = frame(body)
        self.buttons = {}
        button(bar, "☰", self.toggle_tree, side="left", padx=(12, 5), pady=8)
        for k, vi, en in [
            ("calibrate", "Đặt tỉ lệ", "Set scale"),
            ("measure", "Độ dài", "Length"),
            ("edge", "Bắt cạnh", "Snap edge"),
            ("line", "Đường thẳng", "Line"),
            ("circle", "Tròn", "Circle"),
            ("ellipse", "Elip", "Ellipse"),
            ("profile", "Biên dạng", "Profile"),
        ]:
            self.buttons[k] = button(bar, t(vi, en), lambda k=k: self.mode(k))
        button(bar, t("Vừa ảnh", "Fit"), a.fit, side="right", padx=(2, 14))
        button(bar, t("Hoàn tác", "Undo"), self.undo, side="right", padx=3)
        self.tree_panel()
        self.inspector()
        center = self.center = frame(body, INK)
        center.grid(row=1, column=1, sticky="nsew")
        self.guide = label(center, "", WHITE, 10, True, padx=14, pady=9)
        center.bind(
            "<Configure>",
            lambda e: self.guide.config(wraplength=max(130, e.width - 34)),
        )
        a.slider = tk.Scale(
            center, from_=0, to=0, orient="horizontal", highlightthickness=0
        )
        a.slider.bind(
            "<ButtonRelease-1>", lambda e: a.run("frame", index=a.slider.get())
        )
        a.c = tk.Canvas(center, bg=PALE, highlightthickness=0, cursor="crosshair")
        a.c.pack(fill="both", expand=True)
        for event, fun in [
            ("<Configure>", lambda e: a.draw()),
            ("<Button-1>", a.click),
            ("<MouseWheel>", a.wheel),
            ("<Button-3>", lambda e: a.fit()),
            ("<Shift-Button-1>", self.pin),
            ("<Motion>", self.preview),
            ("<Leave>", lambda e: a.c.delete("preview")),
            ("<Button-2>", lambda e: setattr(a, "pan", (e.x, e.y))),
            ("<B2-Motion>", self.drag),
        ]:
            a.c.bind(event, fun)
        self.welcome = frame(a.c, PALE)
        button(self.welcome, t("  Mở ảnh để đo  ", "  Open images  "), self.add, True)
        button(
            self.welcome,
            t("  Phân tích video  ", "  Analyze video  "),
            self.analyze_video,
        )
        self.try_button = button(
            self.welcome,
            t("  Thử với 3 ảnh mẫu  ", "  Try 3 sample views  "),
            self.example,
        )
        button(self.welcome, t("  Mở dự án  ", "  Open project  "), self.open_project)
        body.bind("<Configure>", lambda e: self.arrange())
        refresh(a)
        self.message()

    def arrange(self):
        loaded = self.a.im is not None
        visible = (
            self.body.winfo_width() >= 1130
            if self.show_tree is None
            else self.show_tree
        )
        if loaded:
            self.bar.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 1))
            self.right.grid(row=1, column=2, sticky="nsew", padx=(1, 0))
            if not self.guide.winfo_manager():
                self.guide.pack(before=self.a.c, fill="x")
        else:
            self.bar.grid_remove()
            self.guide.pack_forget()
            self.right.grid_remove()
        if loaded and visible:
            self.left.grid(row=1, column=0, sticky="nsew", padx=(0, 1))
        else:
            self.left.grid_remove()

    def toggle_tree(self):
        self.show_tree = not bool(self.left.winfo_manager())
        self.arrange()

    def tree_panel(self):
        t, a = self.t, self.a
        left = self.left = frame(self.body, width=224)
        left.pack_propagate(False)
        label(left, t("ẢNH VÀ SỐ ĐO", "IMAGES & RESULTS"), SUB, 9, True).pack(
            anchor="w", padx=15, pady=(16, 10)
        )
        button(
            left,
            t("Xuất DXF + CSV", "Export DXF + CSV"),
            self.export_selection,
            side="bottom",
            fill="x",
            padx=12,
            pady=(4, 12),
        )
        button(
            left,
            t("Nhóm mục đã chọn", "Group selection"),
            self.group,
            side="bottom",
            fill="x",
            padx=12,
            pady=2,
        )
        label(
            left, t("Giữ Ctrl để chọn nhiều mục.", "Ctrl+click to select more."), SUB, 9
        ).pack(side="bottom", pady=6)
        s = ttk.Scrollbar(left)
        s.pack(side="right", fill="y")
        tree = a.tree = ttk.Treeview(
            left, show="tree", style="Vision.Treeview", yscrollcommand=s.set
        )
        s.config(command=tree.yview)
        tree.pack(fill="both", expand=True)
        tree.column("#0", width=192, minwidth=80)
        tree.bind("<<TreeviewSelect>>", self.select)

    def select(self, e):
        a = self.a
        i = a.tree.focus()
        if not i or not a.tree.selection():
            return
        a.tip.set("")
        if i.startswith("I"):
            if i != a.active:
                self.task("select", id=i)
            a.selected = None
            a.draw()
        elif i.startswith("G"):
            g = a.book["groups"][i]
            a.tip.set(g["name"] + "   ·   " + ", ".join(g["ids"]))
        elif i.startswith("F"):
            view, f = mem.records(a)[i]
            if view != a.active and "error" in self.task("select", id=view):
                return
            a.selected = i
            a.draw()

    def inspector(self):
        right = self.right = frame(self.body, width=318)
        right.pack_propagate(False)
        self.export = button(
            right,
            self.t("Xuất ảnh đo + JSON", "Export marked image + JSON"),
            self.export_image,
            True,
            side="bottom",
            fill="x",
            padx=15,
            pady=12,
        )
        s = ttk.Scrollbar(right)
        self.scrollbox = box = tk.Canvas(
            right, bg=WHITE, highlightthickness=0, yscrollcommand=s.set
        )
        s.config(command=box.yview)
        s.pack(side="right", fill="y")
        box.pack(fill="both", expand=True)
        self.fields = frame(box)
        inner = box.create_window(0, 0, window=self.fields, anchor="nw")
        self.fields.bind(
            "<Configure>", lambda e: box.config(scrollregion=box.bbox("all"))
        )
        box.bind("<Configure>", lambda e: box.itemconfigure(inner, width=e.width))

    def scroll(self, e):
        if (
            str(e.widget).startswith(str(self.scrollbox))
            and self.fields.winfo_height() > self.scrollbox.winfo_height()
        ):
            self.scrollbox.yview_scroll(-1 if e.delta > 0 else 1, "units")

    def direction(self):
        a, t = self.a, self.t
        if a.cam is not None:
            if not a.cam.ready:
                return t(
                    "Đang kết nối camera. Esc để dừng.",
                    "Connecting to camera. Esc to stop.",
                )
            if a.writer:
                return t(
                    "● Đang quay. Giữ từng vật rõ nét trước khi đổi.",
                    "● Recording. Pause on each part before switching.",
                )
            return t(
                "Chụp ảnh để đo hoặc quay một loạt sản phẩm.",
                "Take a photo or record several products.",
            )
        if a.proposal:
            return t(
                "Kiểm tra vạch vàng trước khi chấp nhận.",
                "Check the yellow ticks before accepting.",
            )
        k, n = a.mode, len(a.clicks)
        if k == "multi":
            return t(
                f"Chọn vạch {n+1} / {a.count} theo cùng một chiều.",
                f"Pick tick {n+1} of {a.count} in the same direction.",
            )
        if k == "plane":
            return t(
                f"Góc {n+1} / 4   ·   Đi quanh hình chữ nhật theo thứ tự.",
                f"Corner {n+1} of 4   ·   Follow the rectangle in order.",
            )
        if k in SHAPES + ("region5", "auto"):
            return (
                t(
                    "Chọn góc đối diện để khép vùng.",
                    "Click the opposite corner to finish.",
                )
                if n
                else t(
                    "Chọn góc trên bên trái của vùng cần phân tích.",
                    "Click the top-left corner of the region.",
                )
            )
        if k == "calibrate":
            return (
                t(
                    "Chọn vạch thứ hai đúng khoảng đã nhập.",
                    "Click the second tick at the entered distance.",
                )
                if n
                else t(
                    "Nhập khoảng cách thật rồi chọn vạch đầu tiên.",
                    "Enter the real distance, then click the first tick.",
                )
            )
        return (
            t("Chọn điểm cuối để xem số đo.", "Click the end point to see the result.")
            if n
            else t(
                "Chọn điểm đầu trên vật cần đo.", "Click the start point on the part."
            )
        )

    def sync(self):
        a, t = self.a, self.t
        self.arrange()
        if a.im is None:
            return
        h, w = a.im.shape[:2]
        k = a.mode
        self.guide.config(
            text=friendly(self.error, self.vi) if self.error else self.direction(),
            fg=GOLD if self.error else WHITE,
        )
        a.status.config(
            text=f"{w} × {h} px     /     {getattr(a,'s',1)*100:.0f}%     /     "
            + t(
                f"{len(a.rows)} số đo",
                "1 measurement" if len(a.rows) == 1 else f"{len(a.rows)} measurements",
            )
        )
        for key, b in self.buttons.items():
            active = key == ("calibrate" if k in REF else k)
            enabled = a.cam is None and (key not in ("measure", "edge") or bool(a.ref))
            b.rest = MINT if active else PALE
            b.config(
                bg=b.rest,
                fg=TEAL if active else TEXT,
                state="normal" if enabled else "disabled",
            )
        self.export.config(
            state=(
                "normal"
                if a.cam is None
                and (a.ref or a.features or (a.cad and "result" in a.cad))
                else "disabled"
            )
        )
        sig = (
            a.active,
            k,
            a.count,
            id(a.ref),
            bool(a.proposal),
            a.selected,
            len(a.rows),
            len(a.features),
            a.cam is not None,
            bool(a.cam and a.cam.ready),
            a.writer is not None,
            a.video,
        )
        if sig != self.signature:
            self.signature = sig
            self.render_fields()

    def render_fields(self):
        a, t, fields = self.a, self.t, self.fields
        for child in fields.winfo_children():
            child.destroy()
        self.scrollbox.yview_moveto(0)

        def say(s, fg=SUB, size=10, bold=False, pad=(5, 2), parent=fields):
            label(parent, s, fg, size, bold, wraplength=270).pack(
                fill="x", padx=16, pady=pad
            )

        def title(s):
            say(s, TEAL, 9, True, (17, 4))

        def action(s, fn, highlight=False):
            return button(fields, s, fn, highlight, fill="x", padx=16, pady=(6, 0))

        def entry(caption, var):
            say(caption, TEXT, 10, True, (11, 4))
            box = tk.Entry(
                fields,
                textvariable=var,
                font=("Segoe UI", 11),
                fg=TEXT,
                relief="flat",
                bg=PALE,
                highlightthickness=1,
                highlightbackground=LINE,
                highlightcolor=TEAL,
            )
            box.pack(fill="x", ipady=6, padx=16)
            box.bind("<Return>", lambda e: a.c.focus_set())
            box.bind("<FocusIn>", lambda e: box.select_range(0, "end"))

        k = a.mode
        if a.video and a.cam is None:
            title(t("VIDEO HIỆN TẠI", "CURRENT VIDEO"))
            action(
                t("Phân tích cả video", "Analyze entire video"),
                self.analyze_video,
                True,
            )
            say(
                t(
                    "Kéo thanh bên dưới để chọn một khung hình đo riêng.",
                    "Use the slider to measure one frame separately.",
                )
            )
        if a.cam is not None:
            title(t("CAMERA TRỰC TIẾP", "LIVE CAMERA"))
            if not a.cam.ready:
                action(
                    t("Dừng kết nối", "Cancel connection"), lambda: a.run("stop"), True
                )
            elif a.writer:
                action(
                    t("Dừng và xem video", "Stop and review video"),
                    lambda: a.run("stop"),
                    True,
                )
            else:
                action(t("Ghi hình", "Record video"), lambda: a.run("record"), True)
                action(t("Chụp ảnh", "Take photo"), lambda: a.run("snap"))
                action(t("Tắt camera", "Stop camera"), lambda: a.run("stop"))
        elif a.proposal:
            title(t("KIỂM TRA TỈ LỆ", "VERIFY SCALE"))
            say(
                t(
                    "Hai vạch vàng kề nhau có cách nhau đúng 10 mm?",
                    "Are adjacent yellow marks exactly 10 mm apart?",
                ),
                TEXT,
                13,
                True,
            )
            say(
                t(
                    "So với số in trên thước. Nếu không chắc, hãy chọn lại bằng tay.",
                    "Compare the printed labels. If unsure, choose the ticks manually.",
                )
            )
            action(
                t("Đúng, dùng bước 10 mm", "Yes, use 10 mm spacing"), self.accept, True
            )
            action(
                t("Bỏ và chọn bằng tay", "Discard and pick manually"),
                lambda: self.mode("calibrate"),
            )
        elif k in REF:
            title(t("01    /    ĐẶT TỈ LỆ", "01    /    SET SCALE"))
            opts = {
                "calibrate": t("Hai vạch đã biết", "Two known ticks"),
                **{
                    f"multi{n}": t(f"{n} vạch cách đều", f"{n} equally spaced ticks")
                    for n in (3, 4, 5)
                },
                "plane": t("Bốn góc hình chữ nhật", "Four rectangle corners"),
                "region5": t("Tìm thước trong vùng", "Scan a ruler region"),
                "auto": t("Tìm hai vạch trong vùng", "Find two ticks in region"),
            }
            combo = ttk.Combobox(
                fields,
                values=list(opts.values()),
                state="readonly",
                font=("Segoe UI", 10),
            )
            combo.pack(fill="x", ipady=5, padx=16, pady=(4, 5))
            combo.set(
                opts.get(
                    "multi" + str(a.count) if k == "multi" else k, opts["calibrate"]
                )
            )
            combo.bind(
                "<<ComboboxSelected>>", lambda e: self.mode(list(opts)[combo.current()])
            )
            combo.bind("<MouseWheel>", lambda e: "break")
            if k == "plane":
                entry(t("Cạnh 1 · mm", "First side · mm"), a.length)
                entry(t("Cạnh 2 · mm", "Second side · mm"), a.height)
                say(
                    t(
                        "Đi từ đầu đến cuối cạnh 1 rồi lần lượt chọn hai góc còn lại. Vật phải cùng mặt phẳng.",
                        "Start along side 1, then pick the other two corners in order. Measure on that plane.",
                    )
                )
            elif k in ("calibrate", "multi"):
                multi = k == "multi"
                entry(
                    (
                        t("Mỗi khoảng · mm", "Each interval · mm")
                        if multi
                        else t("Khoảng cách thật · mm", "Known distance · mm")
                    ),
                    a.length,
                )
                say(
                    t(
                        "Với các vạch 1, 2, 3 cm, nhập 10. Chọn 4–5 vạch để kiểm tra chéo.",
                        "For 1, 2, 3 cm marks, enter 10. Use 4–5 marks for a cross-check.",
                    )
                    if multi
                    else t(
                        "Ví dụ, từ 2 đến 5 cm, nhập 30. Đặt thước sát vật và cùng mặt phẳng.",
                        "For example, from 2 to 5 cm enter 30. Keep the ruler beside the part on the same plane.",
                    )
                )
            else:
                say(
                    t(
                        "Khoanh một dải thước có ít nhất ba vạch cm và số in rõ.",
                        "Include at least three long centimetre marks with clear numbers.",
                    )
                )
            title(t("TỰ TÌM VẠCH THƯỚC", "AUTOMATIC RULER"))
            action(t("Quét toàn ảnh", "Scan full image"), lambda: self.mode("scan5"))
            action(
                t("Khoanh vùng thước", "Select ruler area"),
                lambda: self.mode("region5"),
            )
            if a.ref:
                action(
                    t("Giữ tỉ lệ cũ và đo", "Keep current scale"),
                    lambda: self.mode("measure"),
                )
        else:
            if a.ref:
                title(t("01    /    TỈ LỆ ĐANG DÙNG", "01    /    ACTIVE SCALE"))
                method = a.ref["method"]
                if method == "plane":
                    say(t("Mặt phẳng · 4 góc", "Plane · 4 corners"), TEXT, 12, True)
                elif method == "multi":
                    say(
                        t("Hình chiếu dọc thước", "Projection along ruler"),
                        TEXT,
                        12,
                        True,
                    )
                elif method == "camera_plane":
                    say(t("Mặt phẳng ước tính", "Estimated plane"), TEXT, 12, True)
                else:
                    say(
                        f"{a.ref['mm']:g} mm    ·    {a.ref['px_mm']:.3f} px/mm",
                        TEXT,
                        12,
                        True,
                    )
                say(
                    t(
                        "Chỉ đo dọc thước, giữa các vạch đã chọn.",
                        "Measure along the ruler, inside the selected span.",
                    )
                    if method == "multi"
                    else t(
                        "Kiểm tra bằng một chiều dài khác trên cùng mặt phẳng.",
                        "Check another known length on the same plane.",
                    )
                )
            title(
                t("02    /    ĐO KÍCH THƯỚC", "02    /    MEASURE")
                if a.ref
                else t("ĐO THEO PIXEL", "PIXEL MEASUREMENTS")
            )
            if k in SHAPES:
                say(
                    t(
                        "Khoanh vừa đủ quanh biên. Kiểm tra đường khớp trước khi dùng.",
                        "Leave a small margin around the edge. Check the fitted outline.",
                    )
                )
            elif k == "edge":
                say(
                    t(
                        "Chọn hai cạnh rõ rồi kiểm tra điểm bắt vào cạnh.",
                        "Choose two high-contrast edges. Verify the snapped points.",
                    )
                )
            entry(t("Tên số đo (tùy chọn)", "Label (optional)"), a.name)
        records = a.rows + a.features
        f = next((x for x in records if a.selected and x.get("id") == a.selected), None)
        if not f and records:
            f = (a.features if k in SHAPES and a.features else a.rows or records)[-1]
        if f:
            title(t("03    /    KIỂM TRA KẾT QUẢ", "03    /    CHECK RESULT"))
            card = frame(fields, "#fff1db" if f.get("warnings") else MINT)
            card.pack(fill="x", padx=16, pady=(3, 6))
            say(f.get("label") or f.get("kind", ""), TEAL, 10, True, (9, 0), card)
            say(value(f), INK, 16, True, (0, 9), card)
            for code in f.get("warnings", []):
                say("!  " + warning(code, self.vi), "#944411", 10, True)
            if "mm" in f and not f.get("warnings"):
                action(
                    t("So với số đo thực…", "Compare with a known value…"),
                    lambda: self.compare_value(f),
                )
            action(t("Xem báo cáo và ảnh đo", "Review results and images"), self.review)
        self.feedback = label(fields, fg=SUB, size=9, wraplength=270)
        self.feedback.pack(fill="x", padx=16, pady=(12, 16))
        self.message()

    def compare_value(self, row):
        # Keep the independent check separate from the scale solution.
        t = self.t
        answer = simpledialog.askstring(
            t("Đối chiếu", "Cross-check"),
            t(
                "Nhập số đo độc lập (mm). Tỉ lệ hiện tại sẽ giữ nguyên.",
                "Enter an independent measurement (mm). The scale will stay unchanged.",
            ),
            parent=self.r,
        )
        if answer is None:
            return
        try:
            known = float(answer.replace(",", "."))
        except ValueError:
            known = 0
        if not math.isfinite(known) or known <= 0:
            self.problem("Spacing must be positive.")
            return
        delta = row["mm"] - known
        note = (
            f"{row['mm']:.3f} − {known:g} = {delta:+.3f} mm  ({100*delta/known:+.2f}%)"
        )
        if messagebox.askyesno(
            t("Ảnh trừ số đo thực", "Photo minus independent value"),
            note
            + "\n\n"
            + t(
                "Ghim chênh lệch này vào ảnh và báo cáo?",
                "Pin this difference to the image and review?",
            ),
            parent=self.r,
        ):
            self.task("annotate", items=[dict(point=row["points"][-1], text=note)])

    def problem(self, message):
        self.error = message
        self.a.tip.set(message)
        self.sync()

    def message(self):
        a = self.a
        if a.tip.get() != self.error:
            self.error = None
        msg = friendly(a.tip.get(), self.vi)
        if a.rows and msg.strip() == value(a.rows[-1]):
            msg = ""
        if a.im is None:
            if hasattr(a, "c") and a.c.winfo_exists():
                empty(a)
        elif hasattr(self, "feedback") and self.feedback.winfo_exists():
            self.feedback.config(text=msg)
            if (
                self.guide.winfo_exists()
                and not self.error
                and self.guide["fg"] == GOLD
            ):
                self.guide.config(text=self.direction(), fg=WHITE)

    def new(self):
        name = simpledialog.askstring(
            self.t("Dự án mới", "New project"),
            self.t("Tên dự án", "Project name"),
            parent=self.r,
        )
        if name:
            self.task("new", name=name)

    def open_project(self):
        t = self.t
        window = tk.Toplevel(self.r)
        window.title(t("Mở dự án", "Open project"))
        window.transient(self.r)
        window.configure(bg=WHITE)
        label(
            window, t("Đã chỉnh sửa gần đây", "Recently changed"), TEXT, 13, True
        ).pack(padx=16, pady=14, anchor="w")
        box = tk.Listbox(
            window,
            width=62,
            height=11,
            bd=0,
            font=("Segoe UI", 10),
            activestyle="none",
            selectbackground=TEAL,
            selectforeground=WHITE,
        )
        box.pack(padx=16, fill="both", expand=True)
        ids = self.task("projects").get("projects", [])
        files = mem.project_files()
        for key in ids:
            try:
                data = json.loads(files[key].read_text("utf8"))
                name = str(data["name"])[:28]
            except (OSError, ValueError, KeyError, TypeError):
                name = "?"
            box.insert("end", f"  {name}     ·     {key}")
        if not ids:
            box.insert(
                "end",
                t(
                    "  Chưa có dự án. Hãy thêm ảnh đầu tiên.",
                    "  No projects yet. Add your first image.",
                ),
            )

        def pick(e=None):
            if ids and box.curselection():
                key = ids[box.curselection()[0]]
                window.destroy()
                self.task("open", id=key)

        def browse():
            path = filedialog.askopenfilename(
                parent=window,
                initialdir=mem.directory(self.a).parent,
                filetypes=[("Argoptes", "project.json")],
            )
            if path:
                if Path(path).resolve().parent.parent not in (
                    mem.ROOT.resolve(),
                    mem.VIDEO_ROOT.resolve(),
                ):
                    messagebox.showinfo(
                        "Argoptes",
                        t("Chọn dự án trong ", "Choose a project inside ")
                        + str(mem.ROOT)
                        + "\n"
                        + str(mem.VIDEO_ROOT),
                        parent=window,
                    )
                    return
                window.destroy()
                self.task("open", id=Path(path).parent.name)

        box.bind("<Double-Button-1>", pick)
        box.bind("<Return>", pick)
        button(window, t("Tìm tệp…", "Browse…"), browse, side="left", padx=16, pady=12)
        button(
            window,
            t("Mở dự án", "Open project"),
            pick,
            True,
            side="right",
            padx=16,
            pady=12,
        )
        window.grab_set()
        box.focus_set()

    def analyze_video(self):
        studio_video.open_panel(self)

    def last_video_review(self):
        if self.video_review:
            self.reveal(self.video_review)
        else:
            self.a.tip.set(
                self.t(
                    "Hãy phân tích video hoặc loạt ảnh trước.",
                    "Analyze a video or a photo sequence first.",
                )
            )

    def add(self):
        paths = filedialog.askopenfilenames(
            parent=self.r,
            filetypes=[
                (
                    self.t("Ảnh", "Images"),
                    "*.jpg *.jpeg *.png *.bmp *.webp *.heic *.heif",
                )
            ],
        )
        for path in paths:
            if "error" in self.a.run("load", path=path):
                return
            self.r.update_idletasks()
        if len(paths) > 1:
            self.a.tip.set(f"Added {len(paths)} images. Select a view to calibrate.")

    def reveal(self, path):
        try:
            os.startfile(str(path))
        except (AttributeError, OSError) as e:
            self.a.tip.set(str(e))

    def review(self, pack=False):
        if not self.a.book["views"]:
            self.a.tip.set("Capture or open an image first.")
            return
        z = self.task("review", zip=pack)
        if "error" not in z:
            self.reveal(Path(z["zip"]).parent if pack else z["index"])

    def export_image(self):
        result = self.a.run("export")
        if "file" in result:
            self.reveal(Path(result["file"]).parent)

    def pin(self, e):
        a = self.a
        if a.im is not None and a.active and a.cam is None:
            pt = [(e.x - a.dx) / a.s, (e.y - a.dy) / a.s]
            text = simpledialog.askstring(
                self.t("Ghim chú thích", "Pin note"),
                self.t("Ghi chú cho điểm này", "Note at this point"),
                parent=self.r,
            )
            if text:
                self.task("annotate", items=[dict(point=pt, text=text)])
        return "break"

    def group(self):
        ids = [i for i in self.a.tree.selection() if i.startswith("F")]
        if not ids:
            self.problem("Ctrl-click features in the project tree.")
            return
        name = simpledialog.askstring(
            self.t("Tạo nhóm", "Create group"),
            self.t("Tên nhóm", "Group name"),
            parent=self.r,
        )
        if name:
            self.task("group", ids=ids, name=name, author="user")

    def export_selection(self):
        ids = list(self.a.tree.selection())
        if len(ids) != 1 or not ids[0].startswith("F"):
            self.problem("Select a line or profile in the tree.")
            return
        z = self.task("export", ids=ids)
        if "dxf" in z:
            self.a.tip.set("Saved DXF + CSV • " + z["dxf"])
            self.reveal(Path(z["dxf"]).parent)

    def clear(self):
        if self.a.features and messagebox.askokcancel(
            "Argoptes",
            self.t(
                "Xóa tất cả biên và hình học trên ảnh này?",
                "Clear all fitted shapes on this image?",
            ),
            parent=self.r,
        ):
            self.a.run("clear4")

    def tool(self, k):
        a = self.a
        if k in ("front", "side", "end"):
            a.proposal = None
        panel4.ui(a, k)
        a.draw()

    def confirm_scale(self):
        a = self.a
        if not a.features and not a.rows:
            return True
        return messagebox.askokcancel(
            "Argoptes",
            self.t(
                "Đổi tỉ lệ sẽ tính lại độ dài và xóa các hình đã khớp trên ảnh này. Tiếp tục?",
                "Changing scale recalculates lengths and removes fitted shapes on this image. Continue?",
            ),
            parent=self.r,
        )

    def accept(self):
        if self.confirm_scale():
            self.a.run("accept")

    def mode(self, k):
        a = self.a
        if a.im is None or a.cam is not None:
            a.tip.set("Capture or open an image first.")
            return
        a.clicks = []
        a.proposal = None
        a.selected = None
        if k == "profile":
            a.mode = k
            a.tip.set(
                "Select opposite corners around the profile. Inspect the orange trace before export."
            )
        elif k in SHAPES:
            panel4.ui(a, k)
        elif k == "scan5":
            a.mode = "region5"
            a.run(k)
        else:
            a.run(k)
        a.draw()

    def undo(self):
        a = self.a
        if a.im is None or a.cam is not None:
            return
        if a.clicks:
            a.clicks.pop()
        elif a.proposal:
            return self.cancel()
        elif a.rows:
            a.selected = None
            a.run("undo")
            a.tip.set("")
        elif a.features:
            a.tip.set(
                self.t(
                    "Dùng Công cụ → Xóa hình học để xóa các biên.",
                    "Use Tools → Clear geometry to remove fitted edges.",
                )
            )
        elif a.ref:
            a.run("undo")
            self.mode("calibrate")
        a.draw()

    def cancel(self):
        a = self.a
        if a.cam is not None:
            a.run("stop")
            return
        if a.im is None:
            return
        a.proposal = None
        a.clicks = []
        a.tip.set("")
        a.c.focus_set()
        a.draw()

    def validate(self):
        a = self.a
        if a.proposal:
            a.tip.set(
                self.t(
                    "Xác nhận bước 10 mm hoặc bỏ gợi ý trước.",
                    "Confirm the 10 mm spacing or dismiss the suggestion first.",
                )
            )
            return False
        if a.mode in ("calibrate", "multi", "plane"):
            for field in ([a.length, a.height] if a.mode == "plane" else [a.length]):
                try:
                    mm = float(field.get().replace(",", "."))
                except ValueError:
                    mm = 0
                if not math.isfinite(mm) or mm <= 0:
                    self.problem(
                        "Spacing must be positive."
                        if field == a.length
                        else self.t(
                            "Nhập độ dài cạnh 2 lớn hơn 0 mm.",
                            "Enter a second side greater than 0 mm.",
                        )
                    )
                    return False
            count = {"multi": a.count, "plane": 4}.get(a.mode, 2)
            if len(a.clicks) == count - 1 and not self.confirm_scale():
                self.cancel()
                return False
        a.selected = None
        if self.error:
            a.tip.set("")
        return True

    def preview(self, e):
        a = self.a
        c = a.c
        c.delete("preview")
        if not a.clicks or a.im is None or a.cam is not None:
            return
        p, q = a.clicks[-1]
        x, y = p * a.s + a.dx, q * a.s + a.dy
        draw = (
            c.create_rectangle
            if a.mode in SHAPES + ("region5", "auto")
            else c.create_line
        )
        color = dict(outline=GOLD) if draw == c.create_rectangle else dict(fill=GOLD)
        draw(x, y, e.x, e.y, width=2, dash=(6, 4), tags="preview", **color)

    def drag(self, e):
        a = self.a
        if a.im is None or a.cam is not None or not hasattr(a, "pan"):
            return
        a.focus = (
            (a.c.winfo_width() / 2 - a.dx - e.x + a.pan[0]) / a.s,
            (a.c.winfo_height() / 2 - a.dy - e.y + a.pan[1]) / a.s,
        )
        a.pan = (e.x, e.y)
        a.draw()

    def example(self):
        if self.demo is not None:
            return
        q = self.demo = queue.Queue()
        self.try_button.config(state="disabled", text=self.t("Đang đo…", "Measuring…"))

        def work():
            try:
                q.put((True, sample()))
            except Exception as e:
                q.put((False, str(e)))

        def poll():
            if q.empty():
                self.r.after(100, poll)
                return
            ok, result = q.get()
            self.demo = None
            self.try_button.config(
                state="normal",
                text=self.t("  Thử với 3 ảnh mẫu  ", "  Try 3 sample views  "),
            )
            if ok:
                self.reveal(result)
            else:
                self.a.tip.set(result)

        threading.Thread(target=work, daemon=True).start()
        poll()

    def check(self):
        job = getattr(self.a, "audit", None)
        if (
            job
            and job.done()
            and not job.cancelled()
            and job.exception()
            and job is not getattr(self.a, "reported", None)
        ):
            self.a.reported = job
            self.a.tip.set("Review save failed: " + str(job.exception()))
        self.r.after(1200, self.check)


def value(f):
    if "mm" in f:
        return f"{f['mm']:.2f} mm"
    if "angle_deg" in f:
        return f"{f['angle_deg']:.2f}°"
    for unit in ("mm", "px"):
        if "axes_" + unit in f:
            return " × ".join(f"{d:.2f}" for d in f["axes_" + unit]) + " " + unit
    return f"{len(f.get('poly_px',[]))} pts"


def refresh(a):
    t = a.tree
    t.delete(*t.get_children())
    name = a.book["name"]
    if name == "New project":
        name = a.ui.t("Dự án mới", "New project")
    a.project.config(text=name[:26])
    for i, v in a.book["views"].items():
        t.insert(
            "",
            "end",
            iid=i,
            text=("●  " if i == a.active else "◇  ") + Path(v["source"]).name,
            open=i == a.active,
        )
        for f in v["features"] + v["rows"]:
            text = f.get("label") or f.get("kind", "")
            t.insert(
                i,
                "end",
                iid=f["id"],
                text=text[:13]
                + "   "
                + value(f)
                + ("  !" if f.get("warnings") else ""),
            )
    for i, g in a.book["groups"].items():
        t.insert("", "end", iid=i, text="◆  " + g["name"])
    if a.video and a.slider["to"]:
        a.slider.pack(side="bottom", fill="x", before=a.c)
    else:
        a.slider.pack_forget()
    if a.active and t.exists(a.active):
        t.see(a.active)
    a.ui.sync()
    if a.im is None:
        empty(a)


def mark(a):
    for i, v in a.book["views"].items():
        if a.tree.exists(i):
            a.tree.item(
                i,
                text=("●  " if i == a.active else "◇  ") + Path(v["source"]).name,
                open=i == a.active,
            )
    if a.video and a.slider["to"]:
        a.slider.pack(side="bottom", fill="x", before=a.c)
    else:
        a.slider.pack_forget()
    a.ui.sync()


def empty(a):
    c, t = a.c, a.ui.t
    c.delete("all")
    w, h = c.winfo_width(), c.winfo_height()
    x, y = w / 2, h / 2
    a.status.config(
        text=t("Sẵn sàng    /    Dữ liệu lưu trên máy", "Ready    /    Local projects")
    )
    if min(w, h) < 40:
        return
    for i in range(-4, 5):
        c.create_line(x + i * 54, y - 188, x + i * 54, y - 44, fill="#e3ebef")
    for j in range(4):
        c.create_line(
            x - 216, y - 186 + 46 * j, x + 216, y - 186 + 46 * j, fill="#e3ebef"
        )
    # Drawing of a flanged plate, with extension lines and a centre mark.
    c.create_polygon(
        x - 115,
        y - 127,
        x - 83,
        y - 159,
        x + 83,
        y - 159,
        x + 115,
        y - 127,
        x + 115,
        y - 88,
        x + 83,
        y - 56,
        x - 83,
        y - 56,
        x - 115,
        y - 88,
        fill=WHITE,
        outline=INK,
        width=3,
    )
    for off, r in [(-81, 11), (0, 36), (81, 11)]:
        c.create_oval(
            x + off - r,
            y - 108 - r,
            x + off + r,
            y - 108 + r,
            fill=MINT,
            outline=TEAL,
            width=2,
        )
        c.create_line(x + off, y - 108 - r - 6, x + off, y - 108 + r + 6, fill=TEAL)
    c.create_line(x - 104, y - 108, x + 104, y - 108, fill=TEAL, dash=(9, 4))
    for side in (-81, 81):
        c.create_line(x + side, y - 163, x + side, y - 199, fill=TEAL)
    c.create_line(x - 81, y - 185, x + 81, y - 185, arrow="both", fill=TEAL, width=2)
    c.create_rectangle(x - 35, y - 201, x + 35, y - 172, outline=PALE, fill=PALE)

    def text(offset, s, fg, size, bold=False):
        c.create_text(
            x,
            y + offset,
            text=s,
            fill=fg,
            font=("Segoe UI", size, "bold" if bold else "normal"),
            width=w - 80,
            justify="center",
        )

    text(-186, "80 mm", TEAL, 10, True)
    text(-8, t("Đo từ ảnh và video", "Measure from photos and video"), INK, 23, True)
    text(
        37,
        t(
            "Đặt thước hoặc bảng chuẩn trong khung hình.",
            "Include a ruler or a reference board in the frame.",
        ),
        SUB,
        12,
    )
    text(
        64,
        t(
            "Quay lần lượt từng sản phẩm hoặc chọn ảnh để đo thủ công.",
            "Record one product at a time or open photos to measure manually.",
        ),
        SUB,
        11,
    )
    c.create_window(x, y + 122, window=a.ui.welcome)
    text(
        175,
        t(
            "Ví dụ dùng 3 ảnh mô phỏng một tấm có lỗ. Dự án của bạn được giữ nguyên.",
            "The demo uses 3 simulated views of a drilled plate and leaves your project unchanged.",
        ),
        SUB,
        9,
    )
    msg = a.tip.get()
    if msg and not msg.startswith(
        ("Keep the ruler", "Pick two ticks", "Select an item")
    ):
        text(209, friendly(msg, a.ui.vi), "#91410a", 10, True)


def markers(a):
    """Draw screen-size labels after resampling so large images stay legible."""
    c = a.c

    def xy(p):
        return p[0] * a.s + a.dx, p[1] * a.s + a.dy

    positions = []
    if a.ref and not a.proposal:
        x, y = xy(a.ref["points"][0])
        u, v = xy(a.ref["points"][1])
        if 0 <= (x + u) / 2 <= c.winfo_width() and 0 <= (y + v) / 2 <= c.winfo_height():
            ty = max(14, min(c.winfo_height() - 14, (y + v) / 2 - 18))
            tx = max(53, min(c.winfo_width() - 53, (x + u) / 2))
            tag = c.create_text(
                tx,
                ty,
                text=f"  R  ·  {a.ref['mm']:g} mm  ",
                font=("Segoe UI", 9, "bold"),
                fill="#9cf6de",
            )
            c.tag_lower(
                c.create_rectangle(*c.bbox(tag), fill=INK, outline=INK, width=3), tag
            )
            positions.append((tx, ty))
    for index, f in enumerate(a.rows):
        x, y = xy(f["points"][0])
        u, v = xy(f["points"][1])
        if (
            max(x, u) < 0
            or min(x, u) > c.winfo_width()
            or max(y, v) < 0
            or min(y, v) > c.winfo_height()
        ):
            continue
        fill = "#8a4109" if f.get("warnings") else "#035f60"
        tx, ty = (x + u) / 2, (y + v) / 2 - 22
        tag = c.create_text(
            tx,
            ty,
            text=f"  {index+1}   ·   {value(f)}  ",
            font=("Segoe UI", 10, "bold"),
            fill=WHITE,
        )
        l, b, r, d = c.bbox(tag)
        tx = max((r - l) / 2 + 4, min(c.winfo_width() - (r - l) / 2 - 4, tx))
        ty = max(15, min(c.winfo_height() - 15, ty))
        for px, py in positions:
            if abs(tx - px) < r - l and abs(ty - py) < 23:
                ty = py + 25 if py + 40 < c.winfo_height() else py - 25
        positions.append((tx, ty))
        c.coords(tag, tx, ty)
        c.tag_lower(
            c.create_rectangle(*c.bbox(tag), fill=fill, outline=fill, width=4), tag
        )
    for j, p in enumerate(a.clicks, 1):
        x, y = xy(p)
        c.create_oval(x - 6, y - 6, x + 6, y + 6, outline=INK, width=2, fill=GOLD)
        c.create_text(
            x + 16, y - 13, text=str(j), fill=GOLD, font=("Segoe UI", 11, "bold")
        )
