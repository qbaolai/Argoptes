"""Tk integration test with simulated camera frames and real AVI timing recovery."""

import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np


def replay_guidance(media):
    """Replay a pinhole camera over one fixed part, without touching a webcam."""
    import cv2 as cv

    import studio_video
    import video_guidance
    import video_source
    import video_twin

    board = cv.aruco.CharucoBoard(
        (7, 10), 24.0, 16.0, cv.aruco.getPredefinedDictionary(cv.aruco.DICT_4X4_50)
    )
    raw = cv.cvtColor(board.generateImage((672, 960)), cv.COLOR_GRAY2BGR)

    def scene(ax=0, ay=0, roll=0, dx=0, z=370, f=680, color=(175, 104, 40), hand=False):
        a, b, r = np.deg2rad([ax, ay, roll])
        R = cv.Rodrigues(np.array([0, 0, r]))[0] @ cv.Rodrigues(np.array([a, b, 0]))[0]
        K = np.array([[f, 0, 240], [0, f, 320], [0, 0, 1]])
        T = np.array([dx, 0, z]) - R @ np.array([84, 120, 0])
        H = K @ np.column_stack([R[:, :2], T]) @ np.diag([0.25, 0.25, 1])
        base = raw.copy()
        if color:
            cv.rectangle(base, (176, 420), (496, 540), color, -1)
        im = cv.warpPerspective(base, H, (480, 640), borderValue=(245, 245, 245))
        if hand:
            cv.rectangle(im, (225, 320), (260, 639), (94, 150, 210), -1)
        return im

    green = (35, 200, 65)
    poses = [
        ({}, "to the side"),
        ({"dx": 19}, "to the side"),
        ({"roll": 22}, "to the side"),
        ({"z": 318}, "to the side"),
        ({"f": 742}, "to the side"),
        ({"ax": 30}, "Perspective changed"),
        ({"ay": -30}, "Perspective changed"),
        ({"hand": True}, "Fingers"),
        ({"ay": 30}, "overhead"),
        ({"color": None}, "Keep the item"),
        ({"ay": -26}, "overhead"),
        ({"color": green}, "to the side"),
        ({"ay": -35, "color": green}, "Perspective changed"),
    ]
    source = media / "guidance.avi"
    out = cv.VideoWriter(str(source), cv.VideoWriter_fourcc(*"MJPG"), 3, (480, 640))
    assert out.isOpened()
    try:
        for spec, _ in poses:
            frame = scene(**spec)
            for _ in range(3):
                out.write(frame)
    finally:
        out.release()
    guide = video_guidance.CaptureGuide()
    count = 0
    with patch.object(video_guidance, "perf_counter") as clock:
        for i, t, image in video_source.Source({"path": str(source)}).frames():
            clock.return_value = 10.0 + t
            before = image.copy()
            message, boxes, marks = guide.guide(image, "en")
            assert np.array_equal(before, image) and len(marks) >= 6
            if i < 15:
                assert "Perspective changed" not in message
            if i == 15:
                assert "still" in message
            if i % 3 == 2:
                spec, expected = poses[i // 3]
                assert expected in message, (spec, message)
            count += 1
        assert count == 3 * len(poses)
        plain = np.full((360, 640, 3), 245, np.uint8)
        cv.rectangle(plain, (130, 100), (480, 180), (160, 80, 40), -1)
        message, boxes, marks = guide.guide(plain, "vi")
        assert "Mất dấu" in message and boxes and not marks
        ruler = plain.copy()
        for x in range(60, 580, 8):
            end = 260 if (x - 60) % 40 == 0 else 245
            cv.line(ruler, (x, 225), (x, end), (25, 25, 25), 2)
        message, boxes, marks = guide.guide(ruler, "en")
        assert "Possible ticks" in message and len(marks) >= 40 and "mm" not in message
        assert all(0 <= u <= 1 and 0 <= v <= 1 for u, v in marks)
        message, _, marks = guide.guide(plain, "en")
        assert "Ticks lost" in message and not marks
        cv.rectangle(plain, (0, 100), (150, 180), (160, 80, 40), -1)
        assert "Step back" in guide.guide(plain, "en")[0]
        # Check the actual worker dispatch as well as the synchronous replay.
        live = studio_video.LiveHints()

        def hold(frame):
            for _ in range(3):
                clock.return_value += 0.35
                live.next_check = 0
                assert live.update(frame, "en") is None
                deadline = time.monotonic() + 4
                while live.pending.empty():
                    assert time.monotonic() < deadline
                    time.sleep(0.01)
                tip = live.update(frame, "en")
            return tip

        face, tilt = scene(), scene(ay=30)
        assert "to the side" in hold(face)
        assert "Perspective changed" in hold(tilt)
        assert "still" in video_twin.live_hint(tilt, "en")
        live.restart()
        assert live.overlay is None
        assert "overhead" in hold(tilt)
    print(
        f"PASS {count} replayed frames, viewpoint, occlusion, clipping and reference loss."
    )


def main(tmp):
    media = tmp / "media"
    media.mkdir()
    os.environ.update(ARGOPTES_DATA=str(tmp), ARGOPTES_MEDIA=str(media))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    import app
    import studio_video as sv
    import video_source

    replay_guidance(media)
    errors = []
    r = app.tk.Tk()
    r.report_callback_exception = lambda kind, error, tb: errors.append(error)
    a = app.App(r)
    r.geometry("900x560+3000+2600")
    r.update()
    main_thread = threading.get_ident()
    hold = threading.Event()
    hint_started = threading.Event()
    hints = []
    jobs = []

    def wait(condition):
        end = time.monotonic() + 6
        while not condition():
            r.update()
            assert not errors, errors
            assert time.monotonic() < end, "Timed out waiting for Studio"
            time.sleep(0.01)

    def hint(frame, lang):
        assert threading.get_ident() != main_thread
        hints.append((lang, max(frame.shape)))
        hint_started.set()
        hold.wait(3)
        return "Camera guidance", [(0.25, 0.25, 0.75, 0.75)], [(0.2, 0.4)]

    def analyze(options, progress, cancel):
        assert threading.get_ident() != main_thread
        jobs.append(options)
        progress(0.5, "Reading frames")
        if len(jobs) == 1:
            assert cancel.wait(5)
            raise InterruptedError
        if len(jobs) == 2:
            raise ValueError("Simulated decoder failure")
        return {
            "review": str(media / "Review.html"),
            "report": str(media / "evidence.json"),
            "products": [{"id": "A"}, {"id": "B"}],
        }

    class Camera:
        def __init__(self):
            self.i = 0
            self.closed = False
            self.read_at = []
            self.suspend = threading.Event()
            self.stuck = threading.Event()
            self.unblock = threading.Event()

        def isOpened(self):
            return True

        def release(self):
            self.closed = True

        def read(self):
            assert not self.closed
            assert threading.get_ident() != main_thread
            if self.suspend.is_set():
                self.stuck.set()
                self.unblock.wait(5)
            time.sleep(0.015)
            self.i += 1
            frame = np.full((576, 1024, 3), (self.i * 10) % 220, np.uint8)
            self.read_at.append(time.perf_counter_ns())
            return True, frame

    class Stalled(Camera):
        def __init__(self):
            super().__init__()
            self.started = threading.Event()
            self.resume = threading.Event()

        def read(self):
            self.started.set()
            self.resume.wait(5)
            return True, np.full((90, 160, 3), 21, np.uint8)

    def run(action, **kw):
        result = a.run(action, **kw)
        assert "error" not in result, result
        return result

    fake = SimpleNamespace(analyze=analyze, live_guide=hint)
    try:
        with patch.dict(sys.modules, {"video_twin": fake}):
            run("language", label="vi")
            project = run("workspace", label="save")
            blocked = Stalled()
            with patch.object(app.cv2, "VideoCapture", return_value=blocked):
                assert not run("camera")["camera_ready"]
                wait(blocked.started.is_set)
                old_session = a.cam
                assert "error" in a.run("record") and "error" in a.run("snap")
                tick = threading.Event()
                r.after(20, tick.set)
                wait(tick.is_set)
                before = time.monotonic()
                a.ui.cancel()
                assert time.monotonic() - before < 0.6
                assert a.cam is None and a.book["id"] == project["project"]
            camera = Camera()
            with patch.object(app.cv2, "VideoCapture", return_value=camera):
                run("camera")
                wait(hint_started.is_set)
                assert hints == [("vi", 960)]
                blocked.resume.set()
                wait(lambda: blocked.closed)
                assert not old_session.thread.is_alive()
                assert a.cam.ready and a.im.shape[:2] == (576, 1024)
                run("record")
                session = a.cam
                recorder = a.writer
                clip = a.writer.path
                assert clip.is_relative_to(media)
                assert "error" in a.run("snap")
                # Simulate a busy Tk event loop. Only previews may be dropped.
                time.sleep(0.18)
                assert session.frames.qsize() == 1 and recorder.count >= 2
                wait(lambda: a.writer.count >= 3)
                assert len(hints) == 1
                hold.set()
                wait(lambda: "Camera guidance" in a.tip.get())
                assert len(a.c.find_withtag("live-object")) == 1
                assert len(a.c.find_withtag("live-reference")) == 1
                camera.suspend.set()
                wait(camera.stuck.is_set)
                final_count = recorder.count
            run("stop")
            assert not camera.closed and not camera.unblock.is_set()
            camera.unblock.set()
            frames = recorder.count
            wait(lambda: camera.closed)
            assert frames == final_count == recorder.count
            assert not a.cam and not a.writer and a.live_task is None
            assert a.video == str(clip) and clip.stat().st_size
            stamp = Path(str(clip) + ".timestamps.csv")
            assert stamp.exists() and not stamp.with_suffix(".csv.part").exists()
            source = video_source.Source({"path": str(clip)})
            times = [t for _, t, _ in source.frames()]
            assert source.meta["clock"] == "host_receive"
            assert len(times) == frames and times[0] == 0 and times[-1] > 0
            assert times == video_source.receiver_times(stamp)
            received = [t for t in camera.read_at if t >= session.record_from][:frames]
            assert len(received) == frames
            np.testing.assert_allclose(
                times, (np.asarray(received) - received[0]) / 1e9, atol=0.01
            )
            run("frame", index=1)
            saved = run("workspace", label="save")
            assert Path(saved["path"]).is_relative_to(media)
            run("language", label="en")
            assert a.video and a.slider.get() == 1 and a.slider["to"] == frames - 1
            run("language", label="vi")
            run("workspace", label="new")
            run("workspace", label="open", options={"id": saved["project"]})
            assert a.frame == 1 and a.video == str(clip) and a.slider.get() == 1
            previous = a.active
            broken = Camera()
            broken.isOpened = lambda: False
            with patch.object(app.cv2, "VideoCapture", return_value=broken):
                run("camera")
                wait(lambda: a.cam is None)
            assert (
                broken.closed
                and a.active == previous
                and a.frame == 1
                and a.video == str(clip)
            )
            assert "error" in a.run("frame", index=frames)
            assert a.frame == 1
            ui = a.ui
            ui.analyze_video()
            p = ui.video_panel
            assert p.paths == [str(clip)] and not p.verified.get()
            p.start.invoke()
            wait(lambda: p.bar["value"] == 0.5)
            p.stop.invoke()
            wait(lambda: p.cancel is None)
            assert not p.result and "hủy" in p.status["text"]
            # prepare() canonicalizes the input path. Windows runners may use an
            # 8.3 alias for TEMP, while the active project keeps its spelling.
            assert Path(jobs[0]["path"]).samefile(clip)
            assert jobs[0] == {
                "path": str(clip.resolve(strict=True)),
                "board": "C01",
                "print_verified": False,
                "verified_plane": False,
            }
            for bad in ("1", "50", "36,36", "abc"):
                p.tags.delete(0, "end")
                p.tags.insert(0, bad)
                p.launch()
                assert p.cancel is None and "35" in p.status["text"]
            p.tags.delete(0, "end")
            p.tags.insert(0, "42, 43")
            p.launch()
            wait(lambda: p.cancel is None)
            assert not p.result and "decoder failure" in p.status["text"]
            assert jobs[1]["identity_tags"] == [42, 43]
            # External paths require confirmation and the originals stay untouched.
            photo = tmp / "ảnh.heic"
            photo.write_bytes(b"fixture")
            with patch.object(
                sv.filedialog, "askopenfilenames", return_value=[str(photo)]
            ):
                p.sources[1].invoke()
            with patch.object(sv.messagebox, "askyesno", return_value=False):
                p.start.invoke()
            assert p.cancel is None and len(jobs) == 2
            p.verified.set(True)
            with patch.object(sv.messagebox, "askyesno", return_value=True):
                p.start.invoke()
            wait(lambda: p.cancel is None)
            copied = Path(jobs[-1]["photos"][0])
            assert (
                copied.resolve(strict=True).is_relative_to(media.resolve(strict=True))
                and copied.read_bytes() == photo.read_bytes()
            )
            assert jobs[-1]["verified_plane"] is True
            assert jobs[-1]["print_verified"] is False
            assert "identity_tags" not in jobs[-1]
            assert p.result and p.bar["value"] == 1
            with patch.object(ui, "reveal") as reveal:
                p.review.invoke()
                reveal.assert_called_once_with(p.result["review"])
            edit = tmp / "edits.json"
            edit.write_text("{}")
            p.bars.invoke()
            with patch.object(sv.filedialog, "askopenfilename", return_value=str(edit)):
                p.sources[2].invoke()
            assert not p.verified.get() and not p.print_verified.get()
            assert p.plane["state"] == p.bars["state"] == "disabled"
            with patch.object(sv.messagebox, "askyesno", return_value=True):
                p.launch()
            wait(lambda: p.cancel is None)
            assert set(jobs[-1]) == {"revision"}
            local = Path(jobs[-1]["revision"])
            assert (
                local.resolve(strict=True).is_relative_to(media.resolve(strict=True))
                and local.read_bytes() == edit.read_bytes()
            )
            p.close()
            assert ui.video_panel is None
            # A changed video disables seeking but does not invalidate the stored PNG.
            clip.touch()
            assert "error" in a.run("frame", index=0)
            run("workspace", label="new")
            run("workspace", label="open", options={"id": saved["project"]})
            assert a.video is None and a.frame == 1 and a.im is not None
            run("language", label="en")
            ui.analyze_video()
            assert ui.video_panel.start["state"] == "disabled"
            ui.video_panel.close()
            from PIL import Image
            from pillow_heif import from_pillow

            heic = media / "thử.heic"
            src = Image.new("RGB", (250, 340), (10, 22, 200))
            src.paste((200, 210, 220), (60, 60, 170, 270))
            from_pillow(src).save(heic)
            run("load", path=str(heic))
            assert a.im.shape == (340, 250, 3) and a.im[0, 0, 0] > 180
        # Exercise the real analysis and review path, independent of simulated errors.
        ui.analyze_video()
        panel = ui.video_panel
        panel.choose("photos", [str(heic)])
        panel.launch()
        wait(lambda: panel.cancel is None)
        assert panel.result and len(panel.result["products"]) == 1, panel.status["text"]
        assert Path(panel.result["review"]).exists()
        first_report = panel.result["report"]
        second = media / "ảnh thứ hai.png"
        src.save(second)
        panel.choose("photos", [str(second)])
        panel.launch()
        wait(lambda: panel.cancel is None)
        assert panel.result and panel.result["report"] != first_report
        with patch.object(
            sv.filedialog,
            "askopenfilename",
            side_effect=[first_report, panel.result["report"]],
        ):
            panel.sources[3].invoke()
        assert panel.mode == "compare" and str(panel.tags["state"]) == "disabled"
        panel.start.invoke()
        wait(lambda: panel.cancel is None)
        assert panel.result and panel.result["action"] == "twin_compare", panel.status[
            "text"
        ]
        assert panel.result["pairs"] and Path(panel.result["review"]).is_file()
        with patch.object(ui, "reveal") as reveal:
            panel.review.invoke()
            reveal.assert_called_once_with(panel.result["review"])
        panel.close()
        # Importing a camera file outside the media folder also preserves the clock.
        selected = tmp / clip.name
        selected.write_bytes(clip.read_bytes())
        sidecar = tmp / stamp.name
        sidecar.write_bytes(stamp.read_bytes())
        staged = sv.prepare(
            [selected], True, threading.Event(), lambda _: None, sidecar
        )
        assert video_source.Source({"path": staged[0]}).timestamps == times
        cancelled = threading.Event()
        old = set(sv.studio_dir().iterdir())
        try:
            sv.prepare([selected], True, cancelled, lambda _: cancelled.set())
        except InterruptedError:
            pass
        else:
            raise AssertionError("Copy should have been cancelled")
        assert set(sv.studio_dir().iterdir()) == old
        a.audit.result()
        assert not errors, errors
        print(
            "PASS Studio webcam timing, local hints, cancel/retry, HEIC, review, revision and reopen."
        )
    finally:
        hold.set()
        a.close()


if __name__ == "__main__":
    base = Path(os.environ.get("ARGOPTES_MEDIA") or tempfile.gettempdir())
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=base) as folder:
        main(Path(folder))
