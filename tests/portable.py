"""Run against a clean extracted Windows distribution, with Studio closed."""

import contextlib, os, sys, subprocess, json, tempfile, time, socket, ctypes
from pathlib import Path

root = Path(sys.argv[1]).resolve()
exe = root / "Argoptes.exe"
check = root / "workflow/argoptes/scripts/check.py"
with tempfile.TemporaryDirectory(prefix="Argoptes QA ") as tmp, contextlib.chdir(tmp):
    os.environ.update(ARGOPTES_EXE=str(exe), ARGOPTES_DATA=tmp)
    subprocess.run([sys.executable, check, "doctor"], check=True, timeout=60)

    def cli(*args, o=None):
        p = subprocess.run(
            [exe, *args],
            input=json.dumps(o),
            capture_output=True,
            text=True,
            timeout=45,
        )
        assert p.returncode == 0, p.stderr
        return json.loads(p.stdout)

    assert set(cli("--schema")["actions"]) == set("survey candidates target plane spatial video axis meridian solid probe network audit inspect cylinder rangefit ruler selfcal bundle fit2d measure gauge cloud dense holes rig cadcheck stepcal pattern brief".split())
    sample = str(root / "assets/argoptes.png")
    o = {"views": [{"path": sample}]}
    reports = []
    for a in ["survey", "inspect"]:
        r = cli(a, "-", o=o)
        p = Path(r["report"])
        assert p.exists() and (p.parent / "survey.jpg").is_file()
        reports.append(str(p))
    assert (p.parent / "map1.png").is_file()
    measured = cli("measure", "-", o=dict(**o,
        reference=dict(a=[1,1],b=[11,1],mm=5),
        segments=[dict(id="QA",a=[2,2],b=[2,12])]))
    assert measured["rows"][0]["estimate_mm"] == 5
    assert Path(measured["maps"][0]).is_file() and Path(measured["csv"]).is_file()
    reports.append(measured["report"])
    import cv2 as cv
    import numpy as np
    img=np.zeros((150,300),np.uint8)
    img[:,80:180]=225
    cv.imencode(".png",img)[1].tofile("edge.png")
    fitted=cli("fit2d","-",o=dict(views=[dict(path=str(Path("edge.png").resolve()))],
        reference=dict(a=[5,10],b=[205,10],mm=100),
        features=[dict(id="Width",a=[78,60],b=[181,60])]))
    assert abs(fitted["rows"][0]["estimate_mm"]-50)<.02
    reports.append(fitted["report"])
    with contextlib.chdir(root):
        short = cli("pattern", "docs/ring/example.json")
        layout = short["layout_hypothesis"]
        assert len(short["conditional_observations"]) == 8 and not short["cad_write"]
        assert layout["station_count"] == 8 and abs(layout["pcd_mm"] - 88) < .1
        assert cli("brief", "-", o={"receipt": short["receipt"]}) == short
        reports.append(short["receipt"]["report"])
    qa = subprocess.run(
        [sys.executable, check, "evidence", *reports], capture_output=True
    )
    assert qa.returncode == 1 and json.loads(qa.stdout)["status"] == "review", qa
    from verify_stdio import exercise
    exercise([str(exe)], root)
    if "--cli-only" in sys.argv[2:]:
        print("Portable CLI and MCP passed. Desktop skipped.")
        sys.exit(0)
    addr = ("127.0.0.1", 48973)
    with socket.socket() as probe:
        probe.bind(addr)
    proc = subprocess.Popen([exe, "--desktop"])
    try:

        def call(action, **options):
            with socket.create_connection(addr, 5) as s:
                s.settimeout(25)
                s.sendall(
                    (
                        json.dumps([Path(".session").read_text(), action, options])
                        + "\n"
                    ).encode()
                )
                result = json.loads(s.makefile("rb").readline())
                assert "error" not in result, result
                return result

        for _ in range(100):
            if Path(".session").exists():
                break
            time.sleep(0.2)
        assert call("show")["source"] == ""
        call("load", path=sample)
        assert call("preview")["jpg"]
        review = call("workspace", label="review", options={})
        assert "ARGOPTES" in Path(review["index"]).read_text("utf8")
        print("CLI, desktop, preview and review passed")
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)
