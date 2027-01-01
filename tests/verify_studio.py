"""Exercise the actual desktop in a disposable data directory, without using a camera."""

import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np


def main(tmp):
    os.environ["ARGOPTES_DATA"] = str(tmp)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    import app
    import studio8

    r = app.tk.Tk()
    errors = []
    r.report_callback_exception = lambda kind, error, tb: errors.append(error)
    a = app.App(r)
    try:
        ui = a.ui

        def viewport(width, height):
            # Hosted runners can clamp top-level windows to a small virtual screen.
            # Exercise the real layout at both target client sizes even on that screen.
            r.geometry(f"{width}x{height}+3100+2200")
            r.update()
            top, bottom, body = ui.panes
            if (
                body.winfo_width() != width
                or r.winfo_height() != height
                or body.winfo_manager() == "place"
            ):
                body.pack_forget()
                body.place(
                    x=0,
                    y=top.winfo_height(),
                    width=width,
                    height=height - top.winfo_height() - bottom.winfo_height(),
                )
                r.update()
            assert body.winfo_width() == width, (
                r.winfo_geometry(),
                body.winfo_geometry(),
            )

        viewport(1240, 780)
        assert not ui.right.winfo_ismapped()
        assert "language" in a.run("language", label="vi")
        viewport(1240, 780)
        testfile = tmp / "scale.png"
        fixture = np.full((500, 800, 3), 244, np.uint8)
        for x in range(100, 701, 100):
            cv2.line(fixture, (x, 150), (x, 230), (32, 37, 42), 3)
        cv2.imencode(".png", fixture)[1].tofile(testfile)
        assert "error" not in a.run("load", path=str(testfile))
        r.update()
        assert ui.left.winfo_ismapped() and ui.right.winfo_ismapped(), (
            r.winfo_geometry(),
            ui.body.winfo_geometry(),
            ui.left.winfo_manager(),
            ui.right.winfo_manager(),
            errors,
        )
        assert ui.buttons["measure"]["state"] == "disabled"

        def pick(x, y):
            a.click(SimpleNamespace(x=a.dx + a.s * x, y=a.dy + a.s * y))
            r.update()

        for bad in ("-10", "NaN", "0", "inf", ""):
            a.length.set(bad)
            pick(100, 150)
            assert not a.clicks and not a.ref and "0 mm" in ui.guide["text"]
        a.length.set("50,0")
        pick(100, 150)
        assert len(a.clicks) == 1 and "thứ hai" in ui.guide["text"]
        ui.preview(SimpleNamespace(x=123, y=195))
        assert a.c.find_withtag("preview")
        ui.cancel()
        assert not a.clicks and not a.c.find_withtag("preview")
        pick(100, 150)
        a.run("language", label="en")
        r.update()
        assert "second" in ui.guide["text"] and len(a.clicks) == 1
        pick(600, 150)
        assert a.mode == "measure" and ui.buttons["measure"]["state"] == "normal"
        a.name.set("Test A")
        pick(200, 225)
        pick(500, 225)
        assert len(a.rows) == 1 and abs(a.rows[0]["mm"] - 30) < 1e-6
        before = a.ref.copy()
        with patch.object(
            studio8.simpledialog, "askstring", return_value="30,2"
        ), patch.object(studio8.messagebox, "askyesno", return_value=True):
            ui.compare_value(a.rows[0])
        notes = a.book["views"][a.active]["pins"]
        assert "-0.200 mm" in notes[0]["text"] and a.ref == before
        ui.mode("plane")
        a.height.set("")
        pick(100, 100)
        assert not a.clicks and "second side" in ui.guide["text"]
        a.height.set("30")
        with patch.object(studio8.messagebox, "askokcancel", return_value=False):
            for p in ((100, 100), (600, 100), (600, 400), (100, 400)):
                pick(*p)
        assert not a.clicks and a.ref == before and len(a.rows) == 1
        with patch.object(studio8.messagebox, "askokcancel", return_value=True):
            for p in ((100, 100), (600, 100), (600, 400), (100, 400)):
                pick(*p)
        assert a.ref["method"] == "plane" and abs(a.rows[0]["mm"] - 30) < 1e-6
        viewport(900, 560)
        assert not ui.left.winfo_ismapped()
        assert ui.right.winfo_ismapped() and a.c.winfo_width() > 350
        e = SimpleNamespace(
            x=a.c.winfo_width() / 2 + 14, y=a.c.winfo_height() / 2, delta=120
        )
        image_x = (e.x - a.dx) / a.s
        a.wheel(e)
        assert abs((e.x - a.dx) / a.s - image_x) < 1e-6
        a.fit()
        ui.mode("profile")
        pick(200, 150)
        ui.cancel()
        assert not a.features and len(a.rows) == 1
        ui.mode("measure")
        a.proposal = [[100, 150], [200, 150]]
        a.draw()
        pick(100, 150)
        assert not a.clicks and a.proposal
        ui.cancel()
        assert a.ref["method"] == "plane" and not a.proposal
        saved = a.run("workspace", label="save")
        assert Path(saved["path"]).is_dir()
        assert "error" not in ui.task("new", name="Second")
        r.update()
        assert not ui.right.winfo_ismapped()
        assert "error" not in ui.task("open", id=saved["project"])
        r.update()
        assert a.rows[0]["label"] == "Test A"
        assert a.book["views"][a.active]["pins"] == notes
        overlay = Path(a.run("export")["file"])
        assert (
            json.loads(overlay.read_text("utf8"))["measurements"][0]["label"]
            == "Test A"
        )
        assert (overlay.parent / "marked.png").stat().st_size > 100
        ui.undo()
        assert not a.rows and a.ref
        ui.undo()
        assert not a.ref and a.mode == "calibrate"
        a.length.set("10")
        ui.mode("multi4")
        for x in [100, 200, 300, 400]:
            pick(x, 150)
        assert a.ref["method"] == "multi"
        pick(100, 150)
        pick(400, 230)
        assert {"off_axis", "far_from_ruler"} <= set(a.rows[-1]["warnings"])
        assert "error" not in a.run("language", label="vi")
        r.update()
        texts = [
            str(w.cget("text"))
            for w in ui.fields.winfo_children()
            if isinstance(w, app.tk.Label)
        ]
        assert any("hình chiếu" in txt for txt in texts)
        assert not errors, errors
        a.audit.result()
        print(
            "Bilingual Studio, input guards, points, zoom, mode changes, cross-checks, exports, reopen and warning tests passed."
        )
    finally:
        a.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        main(Path(d))
