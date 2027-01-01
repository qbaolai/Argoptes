"""Exercise the offline review page with actual managed reports and synthetic images."""

import hashlib
import json
import shutil
import sys
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import verify_pattern
import verify_rig
import verify_stepcal

import audit9
import eyes11 as eyes
from handoff import digest


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.ids = set()
        self.refs = set()
        self.switches = set()
        self.scripts = 0
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        entry = dict(attrs)
        if "id" in entry:
            assert entry["id"] not in self.ids
            self.ids.add(entry["id"])
        if tag == "script":
            self.scripts += 1
            assert "src" not in entry
        if tag == "img":
            assert "alt" in entry
        if tag == "button":
            self.switches.add(entry["data-lang"])
        self.refs.update(entry[k] for k in ("src", "href") if k in entry)


def inspect(result, mode):
    file = Path(result["review_path"])
    html = file.read_text(encoding="utf8")
    page = Page(html)
    assert page.scripts == 1 and page.switches == {"en", "vi"}
    assert 'lang="vi"' in html and 'lang="en"' in html
    assert f'class="notice {mode}"' in html
    assert result["agent"]["reason"] in html and "evidence.json" in page.refs
    assert set(result["agent"]["layers"]) <= page.ids
    assert digest(file) == result["review_sha256"]
    assert not eyes.run("brief", {"receipt": result["receipt"]})["cad_write"]
    for ref in page.refs:
        if ref.startswith("#"):
            assert ref[1:] in page.ids
        else:
            assert Path(ref).name == ref and (file.parent / ref).is_file(), ref
    for name in result["output_sha256"]:
        if name.endswith((".png", ".csv")):
            assert name in page.refs, name
    if mode == "withheld":
        assert "<table>" not in html and not result["agent"]["conditional_observations"]
    return html


def studio(base):
    base.mkdir(parents=True, exist_ok=True)
    im = np.full((460, 860, 3), 224, np.uint8)
    cv.rectangle(im, (210, 110), (650, 330), (97, 125, 60), -1)
    source = hashlib.sha256(im).hexdigest() + ".png"
    assert cv.imwrite(str(base / source), im)
    view = {
        "file": source,
        "source": "Plate & fixture.png",
        "size": [860, 460],
        "features": [],
        "rows": [
            {
                "points": [[210, 110], [650, 110]],
                "id": "length",
                "mm": 110,
                "label": "Length <A>",
                "warnings": ["Check plane"],
            }
        ],
        "pins": [{"text": "Đo lại <script>alert(1)</script>", "point": [550, 202]}],
        "ref": {"method": "line", "mm": 100, "points": [[230, 381], [630, 381]]},
    }
    raw = json.dumps(
        {
            "name": "Studio · Plate & fixture",
            "views": {"Iabcd123456": view},
            "groups": {},
        },
        ensure_ascii=False,
    )
    report = audit9.build(base, raw, pack=True)
    with ZipFile(report["zip"]) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == {
            source,
            "Review/observations.json",
            "Review/index.html",
            "Review/01-Iabcd123456.png",
        }
        assert archive.read("Review/observations.json") == raw.encode()
        page = archive.read("Review/index.html").decode()
        assert page == Path(report["index"]).read_text(encoding="utf8")
        for label in [
            "Ảnh gốc",
            "All overlays",
            "Cảnh báo",
            "Scale reference",
            "Length &lt;A&gt;",
            "Đo lại &lt;script&gt;",
            'data-mode="Iabcd123456-1"',
            f'href="../{source}"',
        ]:
            assert label in page, label
    assert audit9.build(base, raw)["views"] == 1
    print("Bilingual Studio archive and cached rebuild passed")


def run(base):
    base.mkdir(exist_ok=True, parents=True)
    eyes.ROOT = base / "reports"
    studio(base / "studio")
    reports = {}

    def sample(name, action, options, mode):
        report = eyes.run(action, options)
        reports[name] = report["review_path"]
        return report, inspect(report, mode)

    plan = {
        "anchors": {"bar": [100, 0.01]},
        "readings": [
            {"region": "face", "feature": k, "px": n, "sd_px": 1}
            for k, n in (("bar", 1000), ("width", 500))
        ],
    }
    _, html = sample("empty", "network", plan, "forecast")
    assert "No proposed views" in html and "<img" not in html
    plan["candidate_views"] = {
        "Top <script>A</script> & side": {"sd_mm": {"width": 0.1}}
    }
    _, html = sample("network", "network", plan, "forecast")
    assert "&lt;script&gt;A&lt;/script&gt; &amp;" in html and "mm²/s" in html

    # One separate measurement and one using a forbidden control endpoint.
    im = np.full((820, 1600, 3), 230, np.uint8)
    for j in range(-51, 52):
        x = 800 + 13 * j
        cv.rectangle(
            im, (x - 2, 296), (x + 2, 338 if j % 10 == 0 else 320), (25,) * 3, -1
        )
    path = base / "ticks.png"
    assert cv.imwrite(str(path), im)
    view = {
        "path": str(path),
        "tick_mm": 0.5,
        "segments": [
            {"a": [930, 296], "b": [1190, 296]},
            {"a": [280, 296], "b": [1190, 296]},
        ],
    }
    _, html = sample("ruler_missing", "ruler", {"views": [view]}, "withheld")
    assert "20 intervals" in html
    view["numbered_spans"] = [{"a": [280, 296], "b": [670, 296], "mm": 15}]
    _, html = sample("ruler", "ruler", {"views": [view]}, "conditional")
    assert "S2" in html and "Excluded" in html and "10.000" in html

    rig, html = sample(
        "rig", "rig", verify_rig.render(verify_rig.scene(), base / "rig"), "conditional"
    )
    assert 'href="#map2"' in html and "57.000" in html
    _, html = sample(
        "rig_failed",
        "rig",
        verify_rig.render(verify_rig.scene(mode="shared_print"), base / "failed"),
        "withheld",
    )
    assert "tier spacing" in html
    _, html = sample(
        "cadcheck",
        "cadcheck",
        {
            "receipts": [rig["receipt"]],
            "limit_mm": 0.5,
            "distances": [{"id": "span", "ids": ["P", "Q"], "mm": 56}],
        },
        "comparison",
    )
    assert "Above threshold" in html and "+1.000" in html

    opt, *_ = verify_stepcal.scene(base, noise=0)
    sample("stepcal", "stepcal", opt, "conditional")
    view = dict(
        opt["views"][0],
        references=opt["levels"][0]["references"],
        ruler_height_mm=opt["levels"][0]["z_mm"],
        sides=opt["sides"],
    )
    sample(
        "rangefit",
        "rangefit",
        {"views": [view], "supported": True, "frontoparallel": True},
        "withheld",
    )
    refs = []
    for i in range(2):
        plate, _ = sample(
            f"holes{i}", "holes", verify_pattern.render(base, 0, i), "conditional"
        )
        refs.append(plate["receipt"])
    pattern, html = sample(
        "pattern",
        "pattern",
        {"receipts": refs, "same_xy_frame": True, "limit_mm": 0.3, "match_mm": 1},
        "conditional",
    )
    assert "Possible pitch circle" in html and "correspondence.csv" in html
    folder = Path(pattern["review_path"]).parent
    copy = shutil.copytree(folder, base / "Đối chiếu ảnh #1")
    for name in Page(html).refs:
        if not name.startswith("#"):
            assert digest(copy / name) == digest(folder / name)
    print(
        len(reports),
        "offline review pages checked, including cross-view links and a relocated copy",
    )
    return reports


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run(Path(tmp))
