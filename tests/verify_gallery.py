"""Check the published examples offline. No private images or accuracy claims."""

import csv
import hashlib
import math
import re
from itertools import pairwise
from pathlib import Path
from statistics import mean

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
GALLERY = DOCS / "rc19"
PAGES = [ROOT / "README.md", DOCS / "VI.md", ROOT / "workflow/argoptes/SKILL.md"]
EN, VI, SKILL = [p.read_text("utf8") for p in PAGES]

# Bind the reviewed thumbnails to their names. Swapping the two jaw images
# would leave all the dimensions, references and metadata checks intact.
PREVIEWS = {
    "bottle-2.jpg": "d09e38c416fd34b896b47a25067407def8dcbe349b71c5151d19047b1aa8f4be",
    "bottle-3.jpg": "548a331bd3066ee07acb3e6f06674e3c552609e538085382758801d9bc177f37",
    "jaws-board.jpg": "541fc03091759587178b6e7905dd863c4dbe2caf71eaf81656ed6ddf5668ee94",
    "jaws-rail.jpg": "7497eb4625824da5f6126a14a7343c8a58d8fdc4d711342e53ca8c82a3f43159",
    "ruler-2.jpg": "529be34734f44b16670a330fa569d961dad95f61d6e90eb50e3e4bf625c75072",
    "ruler-3.jpg": "d609101546c34a1659f7fff7a7df73256203508a2252063671338c78a317ac9c",
}


def records(path):
    with (DOCS / path).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def published(value, digits=3):
    """Compare numbers at display precision, including Vietnamese decimals."""
    label = f"{value:.{digits}f}"
    assert label in EN and label.replace(".", ",") in VI, label


def check_links():
    for page, text in zip(PAGES, (EN, VI, SKILL)):
        links = re.findall(r'(?:\]\(|(?:src|href)=")([^)"]+)', text)
        local = set()
        for link in links:
            if link.startswith("https://"):
                continue
            name, _, fragment = link.partition("#")
            path = (page.parent / name).resolve() if name else page
            assert path.is_relative_to(ROOT) and path.is_file(), (page, link)
            local.add(path)
            if fragment:
                headings = re.findall(
                    r"^#+ +(.+)$", path.read_text("utf8"), re.MULTILINE
                )
                anchors = {
                    re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-")
                    for h in headings
                }
                assert fragment in anchors, link
        assert GALLERY / "measurements.csv" in local
        assert DOCS / "cp5000/pencil.jpg" in local
        if page != PAGES[-1]:
            assert {GALLERY / name for name in PREVIEWS} <= local, page
            tag = "https://github.com/qbaolai/Argoptes/releases/"
            assert tag + "tag/v1.0.0-rc.19" in links
            for suffix in ("win-x64", "source"):
                assert (
                    tag + f"download/v1.0.0-rc.19/Argoptes-1.0.0-rc.19-{suffix}.zip"
                    in links
                )


def check_assets(rows):
    assert {r["preview"] for r in rows if r["preview"]} == PREVIEWS.keys()
    for name, expected in PREVIEWS.items():
        path = GALLERY / name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, name
        with Image.open(path) as im:
            assert im.format == "JPEG" and not im.getexif()
            assert all(tag == "APP0" for tag, _ in im.applist)
            assert max(im.size) <= 1600
            im.load()
    for r in rows:
        assert all(
            isinstance(v, str) and not re.search(r"[:/\\]", v) for v in r.values()
        ), r
        for axis, field in [("x", "native_width_px"), ("y", "native_height_px")]:
            for end in "ab":
                v = r[end + axis + "_px"]
                assert not v or 0 <= float(v) < int(r[field]), r
        if r["observed_mm"]:
            delta = float(r["observed_mm"]) - float(r["nominal_or_display_mm"])
            assert abs(delta - float(r["observed_minus_reference_mm"])) < 1.1e-6, r
        else:
            assert not r["observed_minus_reference_mm"], r


def endpoints(r):
    return [(float(r[p + "x_px"]), float(r[p + "y_px"])) for p in "ab"]


def check_ruler(rows):
    previous = records("ruler-comparison.csv")
    assert len(previous) == 15
    for method in ("rc10_mm", "p2_mm"):
        published(
            mean(abs(float(r[method]) - float(r["nominal_mm"])) for r in previous), 4
        )
    for photo, ticks, segment in [("2", "202", "8"), ("3", "199", "7")]:
        group = [r for r in rows if r["photo"] == photo]
        assert len(group) == 6 and all(r["case"] == "eye_drops" for r in group)
        fit, check, target, sweep = [
            next(r for r in group if r["role"] == role)
            for role in ("fit", "check", "target", "two_view_sweep")
        ]
        assert sweep["method"] == "rangefit" and sweep["status"] == "depth_unresolved"
        assert not sweep["observed_mm"] and sweep["preview"] == f"bottle-{photo}.jpg"
        rejected = [r for r in group if r["role"] == "wrong_pitch"]
        assert {r["pitch_mm"] for r in rejected} == {"0.25", "1"}
        for r in rejected:
            early = photo == "3" and r["pitch_mm"] == "1"
            assert r["status"] == (
                "rejected_before_report" if early else "scale_conflict"
            )
            assert not r["observed_mm"] and not r["preview"]
        intervals = []
        for r in (fit, check, target):
            assert r["method"] == "ruler" and r["feature"] == "along_graduated_edge"
            assert r["ticks"] == ticks and r["pitch_mm"] == "0.5"
            assert r["status"] == ("conditional" if r is target else "control")
            assert r["nominal_or_display_mm"] == ("10" if r is target else "20")
            assert r["preview"] == f"ruler-{photo}.jpg"
            axis = 0 if photo == "2" else 1
            a, b = endpoints(r)
            assert abs(a[1 - axis] - b[1 - axis]) < 0.05 * abs(a[axis] - b[axis])
            intervals.append(sorted((a[axis], b[axis])))
        assert all(a[1] < b[0] for a, b in pairwise(intervals))
        old = next(
            r for r in previous if r["photo"] == photo and r["segment"] == segment
        )
        assert abs(float(old["p2_mm"]) - float(target["observed_mm"])) < 1e-6
        cells = f"| {ticks} | {float(check['observed_mm']):.3f} mm | {float(target['observed_mm']):.3f} mm |"
        assert cells in EN and cells.replace(".", ",") in VI, cells


def check_jaws(rows):
    group = [r for r in rows if r["photo"] == "13"]
    assert len(group) == 21 and all(r["case"] == "caliper" for r in group)
    gaps = [r for r in group if r["feature"] == "jaw_gap"]
    assert len(gaps) == 4
    for r in gaps:
        assert r["nominal_or_display_mm"] == "24.03" and endpoints(r) == endpoints(
            gaps[0]
        )
        published(float(r["observed_mm"]))
    for kind, lengths in [("board", [96]), ("rail", [20, 30, 30, 20])]:
        refs = [r for r in group if r["feature"].startswith(kind + "_span_")]
        assert sorted(int(r["nominal_or_display_mm"]) for r in refs) == sorted(lengths)
        jaw = next(r for r in gaps if r["role"] == kind + "_transfer")
        assert jaw["status"] == "review"
        assert all(r["status"] == "reference" and not r["observed_mm"] for r in refs)
        for r in refs + [jaw]:
            assert r["method"] == "fit2d" and r["preview"] == f"jaws-{kind}.jpg"
            mm = math.dist(*endpoints(r)) / float(r["reference_px_per_mm"])
            expected = r["observed_mm"] if r is jaw else r["nominal_or_display_mm"]
            assert abs(mm - float(expected)) < 0.00002, r
        published(abs(float(jaw["observed_minus_reference_mm"])))
    # Better interpolation on the rail did not justify off-axis transfer.
    errors = []
    for method in ("diagnostic_linear", "diagnostic_projective"):
        held = [r for r in group if r["method"] == method and r["role"] == "held_out"]
        assert sorted(int(r["nominal_or_display_mm"]) for r in held) == [
            10,
            90,
            110,
            130,
            150,
            170,
        ]
        assert all(r["status"] == "diagnostic_only" for r in held)
        gap = next(r for r in gaps if r["method"] == method)
        assert gap["status"] == "invalid_transfer"
        mae = mean(abs(float(r["observed_minus_reference_mm"])) for r in held)
        published(mae)
        errors.append((mae, abs(float(gap["observed_minus_reference_mm"]))))
    assert errors[1][0] < errors[0][0] and errors[1][1] > errors[0][1]


def check_earlier_examples():
    pencil = records("cp5000/ledger.csv")
    assert len(pencil) == 8
    for r in pencil:
        mm = float(r["projection_mm"])
        assert abs(mm - float(r["CAD_mm"]) - float(r["delta_mm"])) < 1e-6
        if r["feature"] in {"Pencil", "Metal guide", "Holster"}:
            published(mm, 2)
    g01 = [r for r in records("G01.csv") if r["photo_minus_caliper_mm"]]
    mae = mean(abs(float(r["photo_mm"]) - float(r["caliper_mm"])) for r in g01)
    assert len(g01) == 11 and f"{mae:.2f} mm" in EN
    sweep = records("bottle.csv")
    published(
        mean(
            abs(float(r["v1_diameter_mm"]) - float(r["v2_diameter_mm"])) for r in sweep
        ),
        4,
    )


if __name__ == "__main__":
    rows = records("rc19/measurements.csv")
    assert len(rows) == 33
    check_links()
    check_assets(rows)
    check_ruler(rows)
    check_jaws(rows)
    check_earlier_examples()
    print(
        "Public gallery verified: 33 records, 6 previews, links and historical comparisons"
    )
