"""Exercise the public state and comparison actions on two synthetic captures."""

import csv
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote

import cv2 as cv

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import benchmark_twin_sessions as b

import video_frames as vf
from eyes11 import run


def token(summary):
    return {key: summary[key] for key in ("report", "sha256", "manifest_sha256")}


def rejected(left, right):
    try:
        run("twin_compare", {"left": left, "right": right})
    except ValueError:
        return
    raise AssertionError("Accepted a duplicate or unverified receipt")


def check_envelopes(receipt, item, truth, labels):
    """Use known source episodes, not an assumed identity based on product numbering."""
    options = {"receipt": receipt, "product": item["id"]}

    def at(frame):
        return run("twin_state", dict(options, frame=frame))["products"][0]

    model = item["envelope_model"]
    assert [s["state"] for s in model["sequence"]] == labels, model
    assert len(model["states"]) == 2
    assert model["current_state"] is None and model["physical_stops"] is None
    assert not model["cad_write"] and not model["independent_physical_validation"]
    assert abs(model["common_width_mm"] - truth[b.SPAN]["width"]) <= b.LIMIT
    for s in model["sequence"]:
        assert len(s["frames"]) >= 3
        f = s["frames"][0]
        row = at(f)
        assert row["current_state"] is None and row["envelope_at_frame"] == s
        assert row["envelope_model"] == model
        assert {m["frame"] for m in row["conditional_observations"]} == {f}
        for key in ("length", "width"):
            assert abs(s[key + "_mm"] - truth[f][key]) <= b.LIMIT
    # The tool is absent between the two observed configurations.
    absent = at(2 * b.SPAN)
    assert (
        absent["envelope_at_frame"] is None and not absent["conditional_observations"]
    )
    assert at(None)["envelope_at_frame"] is None
    assert len(model["changes"]) == len(labels) - 1
    for j, change in enumerate(model["changes"]):
        assert not change["observed_continuously"]
        assert [change["from"], change["to"]] == labels[j : j + 2]
        assert abs(change["width_delta_mm"]) <= b.LIMIT
        assert change["length_delta_mm"] * (1 if j == 0 else -1) > 10


def check_report(result, expected):
    report = Path(result["report"])
    body = b.read(report)
    assert b.digest(report) == result["sha256"]
    assert body["schema"] == "argoptes.comparison/1" and body["inputs"] == expected
    assert not body["identity_confirmed"] and not body["same_state_confirmed"]
    assert not body["cad_write"] and not body["conditional_observations"]
    assert not body["independent_physical_validation"]
    assert body["pairs"] == result["pairs"] and body["pairs"]
    html = Path(result["review"]).read_text(encoding="utf8")
    assert "@DATA@" not in html and "Comparison.csv" in html
    differences = []
    for pair in body["pairs"]:
        for side in ("left", "right"):
            view = pair[side]
            root = Path(expected[side]["report"]).parent
            for k in ("review", "geometry", "overlay", "original"):
                target = (report.parent / unquote(view["links"][k])).resolve()
                assert (
                    target.is_file()
                    and target == root / view[k]
                    and target.is_relative_to(root)
                )
        for d in pair["differences"]:
            assert not d["conditional"]
            assert d["absolute_difference"] == abs(d["left"] - d["right"])
            differences.append(d)
    with (report.parent / "Comparison.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert rows and len(rows) == len(differences)
    for row, d in zip(rows, differences, strict=True):
        assert row["scope"] == "diagnostic_only" and row["feature"] == d["feature"]
        assert float(row["absolute_difference"]) == d["absolute_difference"]
    return body


def exercise(root):
    source = root / "video 1.avi"
    spec = b.protocol(170429033 + 109, 1)
    truth = b.record(source, spec)
    first = run("video_twin", dict(b.OPTIONS, path=str(source)))
    a = token(first)
    (tool,) = [p for p in first["products"] if len(p["appearances"]) == 2]
    check_envelopes(a, tool, truth, ["S01", "S02"])
    # Repeat the first two episodes to observe the initial envelope after
    # extension. This is a new fixture and not independent physical validation.
    more = root / "lần 2.avi"
    repeat = dict(spec, episodes=spec["episodes"] + spec["episodes"][:2])
    truth2 = b.record(more, repeat)
    second = run("video_twin", dict(b.OPTIONS, path=str(more)))
    z = token(second)
    (repeated,) = [p for p in second["products"] if len(p["appearances"]) == 3]
    check_envelopes(z, repeated, truth2, ["S01", "S02", "S01"])
    # Select contrasting states only in the test. The ranking never examines
    # the resulting metric difference.
    left, right = tool["envelope_model"]["sequence"]
    controls = {
        "left_product": tool["id"],
        "right_product": repeated["id"],
        "left_frame": left["frames"][0],
        "right_frame": right["frames"][0],
    }
    receipts = {"left": a, "right": z}
    observed = run("twin_compare", {**receipts, **controls})
    body = check_report(observed, receipts)
    assert body["compared"] == 1
    values = {d["feature"]: d for d in body["pairs"][0]["differences"]}
    assert values["length"]["absolute_difference"] > 10
    assert values["width"]["absolute_difference"] <= 2 * b.LIMIT
    saved = root / "receipt.json"
    b.save(saved, z)
    paths = run("twin_compare", dict(controls, left=a["report"], right=str(saved)))
    assert check_report(paths, receipts) == body
    assert paths["report"] != observed["report"]
    rejected(a, a["report"])
    rejected(saved.as_posix(), z)
    rejected(a, dict(z, manifest_sha256="0" * 64))
    # Modify only the private, temporary fixture. Check both entry points.
    geometry = Path(a["report"]).parent / body["pairs"][0]["left"]["geometry"]
    geometry.write_bytes(geometry.read_bytes() + b" ")
    rejected(a, z)
    rejected(a["report"], z["report"])
    print(
        "PASS sampled and repeated envelopes, absence, CSV/HTML links, path/token parity, duplicate and tampered captures."
    )


if __name__ == "__main__":
    cv.setNumThreads(2)
    vf.ROOT.mkdir(parents=True, exist_ok=True)
    initial = vf.ROOT
    with tempfile.TemporaryDirectory(dir=initial) as tmp:
        try:
            vf.ROOT = Path(tmp) / "Argoptes"
            exercise(Path(tmp))
        finally:
            vf.ROOT = initial
