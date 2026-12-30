from locations import ASSETS
import tkinter as tk
from tkinter import ttk, simpledialog, filedialog
from pathlib import Path
import memory8 as mem, panel4

B = "#10161d"
P = "#19232c"
T = "#afbfc7"
W = "#f2f3ee"
A = "#52ddc8"


def setup(a):
    r = a.r
    r.title("Argoptes  |  Observation Studio")
    r.geometry(
        "%dx%d"
        % (
            min(1440, r.winfo_screenwidth() - 36),
            min(890, r.winfo_screenheight() - 120),
        )
    )
    r.geometry("+32+32")
    r.minsize(1000, 655)
    a.book = mem.fresh()
    a.active = None
    a.selected = None

    def frame(parent, bg=P, **kw):
        return tk.Frame(parent, bg=bg, **kw)

    def label(parent, text="", fg=W, size=10, bold=False, **kw):
        return tk.Label(
            parent,
            text=text,
            bg=parent["bg"],
            fg=fg,
            font=("Segoe UI", size, "bold" if bold else "normal"),
            **kw,
        )

    def btn(parent, t, fn, primary=False):
        bg = "#086c62" if primary else "#293844"
        b = tk.Button(
            parent,
            text=t,
            command=fn,
            relief="flat",
            bd=0,
            padx=6,
            pady=5,
            cursor="hand2",
            font=("Segoe UI", 10),
            bg=bg,
            fg="white",
            activebackground="#07534d",
            activeforeground=W,
        )
        b.bind("<Enter>", lambda e: b.config(bg="#425664"))
        b.bind("<Leave>", lambda e: b.config(bg=bg))
        b.pack(side="left", fill="x", expand=True, padx=2, pady=2)
        return b

    def task(k, **o):
        return a.run("workspace", label=k, options=o)

    def new():
        name = simpledialog.askstring("New project", "Project name", parent=r)
        if name:
            task("new", name=name)

    def load():
        path = filedialog.askopenfilename(
            initialdir=mem.ROOT, filetypes=[("Argoptes", "project.json")]
        )
        if path:
            if Path(path).resolve().parent.parent != mem.ROOT.resolve():
                a.tip.set("Open a project inside " + str(mem.ROOT))
                return
            task("open", id=Path(path).parent.name)

    top = frame(r, B)
    top.pack(fill="x")
    r.iconbitmap(str(ASSETS / "argoptes.ico"))
    a.brand = tk.PhotoImage(file=str(ASSETS / "mark32.png"))
    a.logo = tk.PhotoImage(file=str(ASSETS / "mark96.png"))
    label(top, image=a.brand).pack(side="left", padx=(14, 6), pady=9)
    tk.Label(
        top, text="ARGOPTES", font=("Georgia", 15, "bold"), fg="#efbd60", bg=B
    ).pack(side="left")
    a.project = label(top, fg=T)
    a.project.pack(side="left", padx=10)
    actions = frame(top, B)
    actions.pack(side="right", padx=10)
    btn(actions, "New", new)
    btn(actions, "Open project", load)
    btn(actions, "Save   Ctrl+S", lambda: task("save"), True)

    def review(pack=False):
        import os

        z = task("review", zip=pack)
        if "error" not in z:
            os.startfile(str(Path(z["zip"]).parent) if pack else z["index"])

    def pin(e):
        if a.im is not None and a.active and a.cam is None:
            pt = [(e.x - a.dx) / a.s, (e.y - a.dy) / a.s]
            t = simpledialog.askstring("Pin note", "Note at this point", parent=r)
            if t:
                task("annotate", items=[dict(point=pt, text=t)])
        return "break"

    menu = tk.Menu(actions, tearoff=0)
    menu.add_command(label="Open review     Ctrl+R", command=review)
    menu.add_command(label="Export ZIP and show folder", command=lambda: review(True))
    menu.add_separator()
    menu.add_command(
        label="Pin note     Shift + click",
        command=lambda: a.tip.set("Shift-click the image to pin a note."),
    )
    menu.add_command(
        label="Remove last pin on image",
        command=lambda: task("annotate", items=[dict(pop=True)]),
    )
    mb = tk.Menubutton(
        actions,
        text="Review ▾",
        menu=menu,
        bg="#293844",
        fg="white",
        font=("Segoe UI", 10),
        padx=9,
        pady=6,
    )
    mb.pack(side="left", padx=2)
    tools = frame(r)
    tools.pack(fill="x", pady=(1, 0))

    def group(title, items):
        f = frame(tools)
        f.pack(side="left", padx=6, pady=5)
        label(f, title, T, 9, True).pack(anchor="w", padx=3)
        row = frame(f)
        row.pack()
        for t, k in items:
            btn(row, t, k if callable(k) else lambda k=k: a.run(k), k == "measure")

    def roi():
        if a.im is None:
            return
        a.mode = "profile"
        a.clicks = []
        a.tip.set(
            "Select opposite corners around the profile. Inspect the orange trace before export."
        )

    def many():
        paths = filedialog.askopenfilenames(
            filetypes=[("Images", "*.jpg *.jpeg *.png *.bmp *.webp")]
        )
        for path in paths:
            if "error" in a.run("load", path=path):
                return
            r.update_idletasks()
        if paths:
            a.tip.set(f"Added {len(paths)} images. Select a view to calibrate.")

    group(
        "SOURCE",
        [
            ("Open", "browse"),
            ("Add images", many),
            ("Camera", "camera"),
            ("Snap", "snap"),
            ("Record", "record"),
            ("Stop", "stop"),
        ],
    )
    group(
        "GEOMETRY",
        [
            ("Line", lambda: panel4.ui(a, "line")),
            ("Circle", lambda: panel4.ui(a, "circle")),
            ("Ellipse", lambda: panel4.ui(a, "ellipse")),
            ("Profile", roi),
        ],
    )
    group(
        "MEASURE",
        [
            ("Length", "measure"),
            ("Snap edge", "edge"),
            ("Undo", "undo"),
            ("Fit", a.fit),
        ],
    )
    status = frame(r, B)
    status.pack(side="bottom", fill="x")
    a.status = label(status, fg=A, size=9)
    a.status.pack(side="left", padx=12, pady=6)
    label(
        status,
        "Scroll to zoom    •    Middle-drag to pan    •    Right-click to fit",
        T,
        9,
    ).pack(side="right", padx=14)
    l = frame(r, B, width=224)
    l.pack(side="left", fill="y")
    l.pack_propagate(False)
    label(l, "PROJECT", T, 9, True).pack(anchor="w", padx=14, pady=12)
    st = ttk.Style()
    st.theme_use("clam")
    st.configure(
        "Vertical.TScrollbar",
        background="#35444f",
        troughcolor=B,
        arrowcolor=T,
        bordercolor=B,
        lightcolor=B,
        darkcolor=B,
    )
    st.configure("Vision.Treeview", bordercolor=B, lightcolor=B, darkcolor=B)
    mem.ROOT.mkdir(parents=True, exist_ok=True)
    st.configure(
        "Vision.Treeview",
        background=B,
        fieldbackground=B,
        foreground=W,
        borderwidth=0,
        rowheight=29,
        font=("Segoe UI", 10),
    )
    st.map(
        "Vision.Treeview",
        background=[("selected", "#11695e")],
        foreground=[("selected", "white")],
    )

    def group_selected():
        ids = [i for i in a.tree.selection() if i.startswith("F")]
        if not ids:
            a.tip.set("Ctrl-click features in the project tree.")
            return
        name = simpledialog.askstring("Create group", "Group name")
        if name:
            task("group", ids=ids, name=name, author="user")

    def export():
        ids = list(a.tree.selection())
        if not ids or not ids[0].startswith("F"):
            a.tip.set("Select a line or profile in the tree.")
            return
        z = task("export", ids=ids)
        if "dxf" in z:
            a.tip.set("Saved DXF + CSV • " + z["dxf"])

    for t, fn in [("Export DXF + CSV", export), ("Group selection", group_selected)]:
        f = frame(l, B)
        f.pack(side="bottom", fill="x", padx=8, pady=3)
        btn(f, t, fn)
    s = ttk.Scrollbar(l)
    s.pack(side="right", fill="y")
    tree = a.tree = ttk.Treeview(
        l, show="tree", style="Vision.Treeview", yscrollcommand=s.set
    )
    s.config(command=tree.yview)
    tree.pack(fill="both", expand=True)
    tree.column("#0", width=188, minwidth=80)

    def select(e):
        i = tree.focus()
        if not i:
            return
        if i.startswith("I") and i != a.active:
            task("select", id=i)
            return
        if i.startswith("G"):
            g = a.book["groups"][i]
            a.details.set(
                g["name"] + " • " + g["named_by"] + "\n" + ", ".join(g["ids"])
            )
            return
        if i.startswith("F"):
            view, f = mem.records(a)[i]
            if view != a.active and "error" in task("select", id=view):
                return
            a.selected = i
            a.draw()
            a.details.set(
                i
                + "   /   "
                + view
                + "\n"
                + "  ".join(str(f[x]) for x in ["label", "kind", "metric"] if x in f)
                + "\n"
                + ", ".join(f.get("warnings", []))
            )

    tree.bind("<<TreeviewSelect>>", select)
    right = frame(r, width=266)
    right.pack(side="right", fill="y")
    right.pack_propagate(False)

    def title(t):
        label(right, t, A, 9, True).pack(anchor="w", padx=12, pady=(10, 4))

    def entry(parent, var):
        tk.Entry(
            parent,
            textvariable=var,
            bg=B,
            fg=W,
            insertbackground=W,
            relief="flat",
            width=9,
            font=("Segoe UI", 11),
        ).pack(side="left", fill="x", expand=True, ipady=4, padx=2)

    def row(*items):
        f = frame(right)
        f.pack(fill="x", padx=8)
        for t, k in items:
            btn(f, t, lambda k=k: a.run(k))
        return f

    f = frame(right)
    f.pack(side="bottom", fill="x", padx=8, pady=7)
    btn(f, "Export image + JSON", lambda: a.run("export"), True)
    title("CALIBRATION   /   mm")
    label(right, "Spacing or side 1           Side 2", T, 9).pack(anchor="w", padx=10)
    f = row()
    entry(f, a.length)
    entry(f, a.height)
    row(("Full scan", "scan5"), ("Region", "region5"))
    row(("Confirm 10 mm", "accept"), ("Rectify", "rectify5"))
    row(("2 ticks", "calibrate"), ("Find ticks", "auto"))
    row(("3 marks", "multi3"), ("4 marks", "multi4"), ("5 marks", "multi5"))
    row(("Plane from 4 corners", "plane"))
    title("DIMENSION   /   optional label")
    entry(row(), a.name)
    label(right, textvariable=a.note, wraplength=240, justify="left").pack(
        anchor="w", padx=10, pady=6
    )
    title("INSPECTOR")
    a.details = tk.StringVar(value="Select an item in the project tree.")
    label(right, textvariable=a.details, fg=T, wraplength=235, justify="left").pack(
        anchor="w", padx=10
    )
    center = frame(r, "#121b22")
    center.pack(fill="both", expand=True)
    hint = label(center, textvariable=a.tip, wraplength=490, justify="left", fg=W)
    hint.pack(pady=7)
    center.bind("<Configure>", lambda e: hint.config(wraplength=max(160, e.width - 32)))
    a.slider = tk.Scale(
        center, from_=0, to=0, orient="horizontal", bg=P, fg=W, highlightthickness=0
    )
    a.slider.bind("<ButtonRelease-1>", lambda e: a.run("frame", index=a.slider.get()))
    a.c = tk.Canvas(center, bg="#0b1016", highlightthickness=0, cursor="crosshair")
    a.c.pack(fill="both", expand=True)

    def drag(e):
        if a.im is None or a.cam is not None:
            return
        a.focus = (
            (a.c.winfo_width() / 2 - a.dx - e.x + a.pan[0]) / a.s,
            (a.c.winfo_height() / 2 - a.dy - e.y + a.pan[1]) / a.s,
        )
        a.pan = (e.x, e.y)
        a.draw()

    a.c.bind("<Button-2>", lambda e: setattr(a, "pan", (e.x, e.y)))
    a.c.bind("<B2-Motion>", drag)
    r.bind("<Control-s>", lambda e: task("save"))
    r.bind("<Control-o>", lambda e: a.run("browse"))
    r.bind("<Control-z>", lambda e: a.run("undo"))
    a.c.bind("<Shift-Button-1>", pin)
    r.bind("<Control-r>", lambda e: review())

    def results():
        import os
        from locations import DATA

        os.startfile(str(DATA / "Projects"))

    menu.add_separator()
    menu.add_command(label="Open all project folders", command=results)

    def check():
        job = getattr(a, "audit", None)
        if (
            job
            and job.done()
            and not job.cancelled()
            and job.exception()
            and job is not getattr(a, "reported", None)
        ):
            a.reported = job
            a.tip.set("Review save failed: " + str(job.exception()))
        r.after(1200, check)

    check()
    refresh(a)


def refresh(a):
    t = a.tree
    t.delete(*t.get_children())
    a.project.config(text=a.book["name"][:22] + "   /   " + a.book["id"])
    if not a.book["views"]:
        t.insert("", "end", text="No views yet")
    for i, v in a.book["views"].items():
        t.insert(
            "",
            "end",
            iid=i,
            text=("●  " if i == a.active else "◇  ") + Path(v["source"]).name,
            open=i == a.active,
        )
        for f in v["features"] + v["rows"]:
            s = f.get("label") or f.get("kind", "")
            if "mm" in f:
                s += f"   {f['mm']:.2f} mm"
            t.insert(i, "end", iid=f["id"], text=s)
    for i, g in a.book["groups"].items():
        t.insert("", "end", iid=i, text="◆  " + g["name"])
    if a.video and a.slider["to"]:
        a.slider.pack(side="bottom", fill="x", before=a.c)
    else:
        a.slider.pack_forget()


def mark(a):
    for i, v in a.book["views"].items():
        if a.tree.exists(i):
            a.tree.item(
                i, text=("●  " if i == a.active else "◇  ") + Path(v["source"]).name
            )
    a.slider.pack_forget()


def empty(a):
    c = a.c
    c.delete("all")
    w = c.winfo_width()
    h = c.winfo_height()
    for x in range(0, w, 32):
        c.create_line(x, 0, x, h, fill="#121b22")
    for y in range(0, h, 32):
        c.create_line(0, y, w, y, fill="#121b22")
    c.create_image(w / 2, h / 2 - 60, image=a.logo)
    c.create_text(
        w / 2,
        h / 2 + 5,
        text="Open an image to inspect",
        fill=W,
        font=("Segoe UI", 17, "bold"),
    )
    c.create_text(
        w / 2,
        h / 2 + 42,
        text="Ctrl + O    /    Image or video with a reference scale",
        fill=T,
        font=("Segoe UI", 10),
    )
    a.status.config(text="READY    /    No image")
