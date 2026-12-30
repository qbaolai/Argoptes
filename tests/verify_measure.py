"""Point-pair export, input rejection and evidence tampering."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "src"))
import eyes11
import cv2 as cv

with tempfile.TemporaryDirectory() as tmp:
    eyes11.ROOT = Path(tmp)
    o = dict(
        views=[dict(path=str(root / "docs/plate.png"))],
        reference=dict(a=[10, 10], b=[110, 10], mm=20),
        segments=[
            dict(id="Diagonal", a=[10, 10], b=[40, 50], cad_mm=11),
            dict(id="Vertical", a=[5, 5], b=[5, 105]),
        ],
    )
    r = eyes11.run("measure", o)
    assert [v["estimate_mm"] for v in r["rows"]] == [10, 20]
    assert r["rows"][0]["delta_mm"] == -1 and r["rows"][1]["cad_mm"] is None
    assert len(Path(r["csv"]).read_text("utf-8-sig").splitlines()) == 3
    assert all(cv.imread(p) is not None for p in r["maps"])

    def check():
        return subprocess.run(
            [
                sys.executable,
                str(root / "workflow/argoptes/scripts/check.py"),
                "evidence",
                r["report"],
            ],
            capture_output=True,
        ).returncode

    assert check() == 1
    for f in [r["csv"], *r["maps"]]:
        p = Path(f)
        original = p.read_bytes()
        p.write_bytes(b"changed")
        assert check() == 2
        p.write_bytes(original)
    for patch in [
        dict(mm=0),
        dict(mm=float("nan")),
        dict(a=[110, 10]),
        dict(a=[-1, 10]),
        dict(b=[1e6, 0]),
    ]:
        try:
            eyes11.run("measure", dict(o, reference={**o["reference"], **patch}))
        except ValueError:
            continue
        raise AssertionError(patch)
    assert json.loads(Path(r["report"]).read_text("utf8"))["input"] == o
print("measurement evidence passed")
