"""Immutable correction, failed checks, identity, capture order and evidence tests."""

import json
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from verify_twin_scenes import fixture, scale_fixture

import video_frames as vf
from eyes11 import run
from video_source import write_json


def rejects(fn):
    try:
        fn()
    except (ValueError, InterruptedError):
        return
    raise AssertionError("expected rejection")


def load(path):
    return json.loads(Path(path).read_text("utf8"))


def token(s):
    return {k: s[k] for k in ("report", "sha256", "manifest_sha256")}


def exercise(root):
    path = root / "sample.avi"
    scale_fixture(path)
    opts = {
        "path": str(path),
        "print_verified": True,
        "include_frames": [0],
        "verified_plane": True,
        "captured_at": "2027-01-02T12:00:00+07:00",
    }
    first = run("video_twin", opts)
    r = token(first)
    initial = run("twin_state", {"receipt": r, "frame": 0})["products"][0]
    assert initial["current_state"] is None and initial["conditional_observations"]
    before = load(first["report"])
    old = first["products"][0]["appearances"][0]
    e = root / "edits.json"
    write_json(
        e,
        dict(
            r,
            changes={
                old["id"]: {
                    "product": "Product_001",
                    "split": 4,
                    "new_product": "Product_007",
                }
            },
            invalidate_scale=True,
            details=[
                {
                    "frame": 3,
                    "appearance": old["id"],
                    "label": "test",
                    "roi": [0.23, 0.35, 0.8, 0.62],
                },
                {"frame": 4, "appearance": old["id"], "roi": [0.23, 0.35, 0.8, 0.62]},
            ],
        ),
    )
    second = run("video_twin", {"revision": str(e)})
    assert second["version"] == 2
    detail, unlinked = second["details"]
    assert detail["product"] == "Product_001" and unlinked["product"] is None
    assert (
        not detail["conditional"]
        and (Path(second["report"]).parent / detail["overlay"]).is_file()
    )
    assert run(
        "twin_state", {"receipt": token(second), "product": "Product_001", "frame": 3}
    )["products"][0]["operator_regions"] == [detail]
    assert load(second["report"])["previous"]["affected_observations"]
    assert [p["id"] for p in second["products"]] == ["Product_001", "Product_007"]
    assert [
        (a["first"], a["last"]) for p in second["products"] for a in p["appearances"]
    ] == [(0, 3), (4, 9)]
    for p in run("twin_state", {"receipt": token(second)})["products"]:
        assert not p["conditional_observations"]
    assert (
        load(first["report"]) == before
        and vf.sha(Path(first["report"])) == first["sha256"]
    )
    write_json(
        e,
        dict(
            token(second),
            changes={
                second["products"][1]["appearances"][0]["id"]: {
                    "product": "Product_001"
                }
            },
        ),
    )
    third = run("video_twin", {"revision": str(e)})
    assert len(third["products"]) == 1 and len(third["products"][0]["appearances"]) == 2
    assert third["version"] == 3
    write_json(e, dict(r, changes={"A0001": {"product": "../item"}}))
    rejects(lambda: run("video_twin", {"revision": str(e)}))
    token1 = dict(r, product="Product_001", same_item_verified=True)
    opts.update(links={"Product_001": token1})
    rejects(lambda: run("video_twin", opts))
    earlier = root / "earlier.avi"
    fixture(earlier, [(12, [2])])
    opts.update(
        path=str(earlier), captured_at="2026-12-31T20:00:00+07:00", verified_plane=False
    )
    delta = run("video_twin", opts)
    digital = load(Path(delta["report"]).parent / delta["products"][0]["digital_twin"])
    assert digital["chronology"] == "historical" and digital["sequence"] == 2
    assert digital["history"][0]["sha256"] == first["sha256"]
    assert not digital["conditional_observations"]
    write_json(
        e,
        dict(
            token(delta),
            changes={
                delta["products"][0]["appearances"][0]["id"]: {"product": "Product_005"}
            },
        ),
    )
    detached = run("video_twin", {"revision": str(e)})
    assert load(detached["report"])["previous"]["withdrawn_links"] == ["Product_001"]
    assert not run("twin_state", {"receipt": token(detached)})["products"][0]["history"]
    token1["same_item_verified"] = False
    rejects(lambda: run("video_twin", opts))
    from video_twin import analyze

    stop = threading.Event()
    rejects(lambda: analyze({"path": str(earlier)}, lambda f, m: stop.set(), stop))
    csv = Path(str(earlier) + ".timestamps.csv")
    csv.write_text("frame,elapsed_ns\n0,0\n1,10\n", encoding="ascii")
    rejects(lambda: run("video_twin", {"path": str(earlier)}))
    layer = Path(first["report"]).parent / old["views"][0]["overlay"]
    layer.write_bytes(b"changed")
    rejects(lambda: run("twin_state", {"receipt": r}))
    rejects(lambda: run("video_twin", {"revision": str(e)}))
    print(
        "PASS split/merge, withdrawn scale, stale or late capture, tamper, timing and cancellation"
    )


if __name__ == "__main__":
    vf.ROOT.mkdir(parents=True, exist_ok=True)
    initial_root = vf.ROOT
    with tempfile.TemporaryDirectory(dir=initial_root) as tmp:
        try:
            vf.ROOT = Path(tmp) / "Argoptes"
            exercise(Path(tmp))
        finally:
            vf.ROOT = initial_root
