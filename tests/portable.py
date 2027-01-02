"""Run against an extracted Windows package. Use --cli-only to skip Studio."""

import base64
import contextlib
import csv
import json
import math
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import cv2 as cv
import numpy as np


def check_examples(root):
    """Check the published previews and ledger without claiming physical accuracy."""
    folder = root / "docs/rc19"
    with (folder / "measurements.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    expected = {
        "bottle-2.jpg",
        "bottle-3.jpg",
        "ruler-2.jpg",
        "ruler-3.jpg",
        "jaws-board.jpg",
        "jaws-rail.jpg",
    }
    assert {row["preview"] for row in rows if row["preview"]} == expected
    for name in sorted(expected):
        decoded = cv.imdecode(
            np.frombuffer((folder / name).read_bytes(), np.uint8), cv.IMREAD_COLOR
        )
        assert decoded is not None and min(decoded.shape[:2]) >= 480, name
    for row in rows:
        if row["observed_mm"]:
            err = float(row["observed_mm"]) - float(row["nominal_or_display_mm"])
            assert math.isclose(
                err, float(row["observed_minus_reference_mm"]), abs_tol=2e-6
            ), row
        for axis, side in [("x", "width"), ("y", "height")]:
            for point in ("a", "b"):
                value = row[f"{point}{axis}_px"]
                if value:
                    assert 0 <= float(value) < int(row[f"native_{side}_px"]), row
    targets = [r for r in rows if r["role"] == "target"]
    assert len(targets) == 2 and all(
        r["status"] == "conditional" and r["observed_mm"] for r in targets
    )
    unresolved = [r for r in rows if r["feature"] == "body_diameter"]
    assert len(unresolved) == 2 and all(
        r["status"] == "depth_unresolved" and not r["observed_mm"] for r in unresolved
    )
    jaws = [r for r in rows if r["feature"] == "jaw_gap" and r["preview"]]
    assert {r["preview"] for r in jaws} == {"jaws-board.jpg", "jaws-rail.jpg"}
    assert all(
        r["status"] == "review" and float(r["nominal_or_display_mm"]) == 24.03
        for r in jaws
    )
    print("Six real-photo previews and measurement ledger passed")


def close_desktop(proc):
    """Deliver Tk's normal close event only to a window owned by the QA child."""
    import win32con
    import win32gui
    import win32process

    def post_close(hwnd, _):
        if (
            win32process.GetWindowThreadProcessId(hwnd)[1] == proc.pid
            and win32gui.GetClassName(hwnd) == "TkTopLevel"
        ):
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        return True

    try:
        if proc.poll() is None:
            win32gui.EnumWindows(post_close, None)
        assert proc.wait(timeout=12) == 0, "Studio exited abnormally"
    finally:
        # A failure to shut down gracefully fails this test. Never touch other PIDs.
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)


def check_desktop(command, data):
    # Let Windows assign a free loopback port. Never fall back to the user's Studio.
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        addr = probe.getsockname()
    if addr[1] == 48973:
        raise RuntimeError("Refusing to test on the normal Studio port")
    data.mkdir()
    session = data / ".session"
    env = dict(os.environ, ARGOPTES_DATA=str(data), ARGOPTES_TEST_PORT=str(addr[1]))
    proc = subprocess.Popen(
        [*command, "--desktop"], env=env, creationflags=subprocess.CREATE_NO_WINDOW
    )
    try:
        deadline = time.monotonic() + 40
        while not session.is_file() or session.stat().st_size < 64:
            if proc.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError("Studio did not create the isolated session")
            time.sleep(0.1)
        token = session.read_text("utf-8")

        def call(action, **options):
            with socket.create_connection(addr, 5) as s:
                s.settimeout(35)
                s.sendall((json.dumps([token, action, options]) + "\n").encode())
                with s.makefile("rb") as stream:
                    result = json.loads(stream.readline())
                assert "error" not in result, result
                return result

        state = call("status")
        assert not state["source"] and not state["camera"] and not state["busy"]
        # Use a known, writable synthetic image in the isolated project area.
        sample = data / "edge.png"
        image = np.full((200, 320), 210, np.uint8)
        image[55:145, 80:180] = 20
        sample.write_bytes(cv.imencode(".png", image)[1].tobytes())
        state = call("load", path=str(sample))
        assert state["size"] == [320, 200]
        # Language switches must not change the observations or the raw API text.
        instructions = {}
        for lang in ("vi", "en"):
            assert call("language", label=lang)["language"] == lang
            response = call("calibrate", points=[[10, 20], [210, 20]], mm=100)
            assert response["language"] == lang
            instructions[lang] = response
        vi, en = instructions["vi"], instructions["en"]
        assert vi["instruction"] == en["instruction"]
        assert (
            vi["display_hint"]
            and en["display_hint"]
            and vi["display_hint"] != en["display_hint"]
        )
        assert not vi["display_hint"].isascii()
        measured = call("measure", points=[[80, 95], [180, 95]], label="Test")
        assert abs(measured["measurements"][0]["mm"] - 50) < 1e-6
        assert call("language", label="vi")["measurements"] == measured["measurements"]
        raw = base64.b64decode(call("preview")["jpg"], validate=True)
        preview = cv.imdecode(np.frombuffer(raw, np.uint8), cv.IMREAD_COLOR)
        assert preview is not None and preview.shape[:2] == image.shape
        saved = call("workspace", label="save", options={})
        assert Path(saved["path"]).resolve().is_relative_to(data)
        review = call("workspace", label="review", options={})
        index = Path(review["index"]).resolve()
        assert index.is_relative_to(data) and "ARGOPTES" in index.read_text("utf8")
        call("workspace", label="new", options={"name": "Temporary QA"})
        call("workspace", label="open", options={"id": saved["project"]})
        assert call("status")["measurements"] == measured["measurements"]
    finally:
        close_desktop(proc)
    print(
        f"Studio passed on isolated port {addr[1]} including VI/EN, measurement, preview, project reopen and clean exit"
    )


def main(root, cli_only):
    check_examples(root)
    exe = root / "Argoptes.exe"
    check = root / "workflow/argoptes/scripts/check.py"
    with (
        tempfile.TemporaryDirectory(prefix="Argoptes QA ") as tmp,
        contextlib.chdir(tmp),
    ):
        os.environ.update(ARGOPTES_EXE=str(exe), ARGOPTES_DATA=tmp)
        subprocess.run([sys.executable, check, "doctor"], check=True, timeout=60)

        def cli(*args, o=None):
            p = subprocess.run(
                [exe, *args],
                input=json.dumps(o),
                check=False,
                capture_output=True,
                text=True,
                timeout=45,
            )
            assert p.returncode == 0, p.stderr
            return json.loads(p.stdout)

        assert set(cli("--schema")["actions"]) == {
            "survey",
            "candidates",
            "target",
            "plane",
            "spatial",
            "video",
            "video_twin",
            "twin_state",
            "twin_compare",
            "axis",
            "meridian",
            "solid",
            "probe",
            "network",
            "audit",
            "inspect",
            "cylinder",
            "rangefit",
            "ruler",
            "selfcal",
            "bundle",
            "fit2d",
            "measure",
            "gauge",
            "cloud",
            "dense",
            "holes",
            "rig",
            "cadcheck",
            "stepcal",
            "pattern",
            "brief",
        }
        if os.environ.get("ARGOPTES_MEDIA"):
            media = Path(os.environ["ARGOPTES_MEDIA"]).resolve(strict=True)
            with tempfile.TemporaryDirectory(dir=media) as session:
                folder = Path(session)
                movie = folder / "part.avi"
                photo = folder / "part.png"
                writer = cv.VideoWriter(
                    str(movie), cv.VideoWriter_fourcc(*"MJPG"), 12, (480, 320)
                )
                assert writer.isOpened()
                try:
                    for i in range(9):
                        image = np.full((320, 480, 3), 242, np.uint8)
                        image[100:180, 104 + i : 374 + i] = (184, 77, 36)
                        writer.write(image)
                finally:
                    writer.release()
                cv.imencode(".png", image)[1].tofile(str(photo))
                tokens = []
                for spec in ({"path": str(movie)}, {"photos": [str(photo)]}):
                    capture = cli("video_twin", "-", o={**spec, "output": session})
                    assert len(capture["products"]) == 1
                    assert Path(capture["review"]).is_file()
                    tokens.append(
                        {k: capture[k] for k in ("report", "sha256", "manifest_sha256")}
                    )
                state = cli("twin_state", "-", o={"receipt": tokens[0], "frame": 0})
                assert state["products"][0]["current_state"] is None
                assert not state["products"][0]["conditional_observations"]
                comparison = cli(
                    "twin_compare",
                    "-",
                    o={"left": tokens[0], "right": tokens[1], "output": session},
                )
                assert comparison["pairs"] and Path(comparison["review"]).is_file()
                assert not comparison["conditional_observations"]
                print("Packaged video, photo, state and comparison passed")
        sample = str(root / "assets/argoptes.png")
        o = {"views": [{"path": sample}]}
        reports = []
        for a in ["survey", "inspect"]:
            r = cli(a, "-", o=o)
            p = Path(r["report"])
            assert p.exists() and (p.parent / "survey.jpg").is_file()
            reports.append(str(p))
        assert (p.parent / "map1.png").is_file()
        measured = cli(
            "measure",
            "-",
            o=dict(
                **o,
                reference={"a": [1, 1], "b": [11, 1], "mm": 5},
                segments=[{"id": "QA", "a": [2, 2], "b": [2, 12]}],
            ),
        )
        assert measured["rows"][0]["estimate_mm"] == 5
        assert Path(measured["maps"][0]).is_file() and Path(measured["csv"]).is_file()
        reports.append(measured["report"])
        img = np.zeros((150, 300), np.uint8)
        img[:, 80:180] = 225
        cv.imencode(".png", img)[1].tofile("edge.png")
        fitted = cli(
            "fit2d",
            "-",
            o={
                "views": [{"path": str(Path("edge.png").resolve())}],
                "reference": {"a": [5, 10], "b": [205, 10], "mm": 100},
                "features": [{"id": "Width", "a": [78, 60], "b": [181, 60]}],
            },
        )
        assert abs(fitted["rows"][0]["estimate_mm"] - 50) < 0.02
        reports.append(fitted["report"])
        with contextlib.chdir(root):
            short = cli("pattern", "docs/ring/example.json")
            layout = short["layout_hypothesis"]
            assert (
                len(short["conditional_observations"]) == 8 and not short["cad_write"]
            )
            assert layout["station_count"] == 8 and abs(layout["pcd_mm"] - 88) < 0.1
            assert cli("brief", "-", o={"receipt": short["receipt"]}) == short
            reports.append(short["receipt"]["report"])
        qa = subprocess.run(
            [sys.executable, check, "evidence", *reports],
            capture_output=True,
            check=False,
        )
        assert qa.returncode == 1 and json.loads(qa.stdout)["status"] == "review", qa
        from verify_stdio import exercise

        exercise([str(exe)], root)
        if cli_only:
            print("Portable CLI and MCP passed. Desktop skipped.")
            return
        # Older builds ignore the test port. Refuse to launch them against a live session.
        from PyInstaller.archive.readers import CArchiveReader

        if b"ARGOPTES_TEST_PORT" not in CArchiveReader(str(exe)).extract("app"):
            raise RuntimeError(
                "This build lacks isolated desktop support. Use --cli-only."
            )
        check_desktop([str(exe)], Path(tmp) / "Studio")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), "--cli-only" in sys.argv[2:])
