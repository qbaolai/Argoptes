"""Exercise 3D landmark comparison across sparse poses and repeated rig captures."""

import csv
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import verify_rig as space

import eyes11 as eyes


def reject(options, expected):
    try:
        eyes.run("cadcheck", options)
    except ValueError as exc:
        assert expected.lower() in str(exc).lower(), str(exc)
    else:
        raise AssertionError(f"Accepted invalid comparison: {expected}")


def run(base):
    eyes.ROOT = base / "results"

    def capture(name, o):
        return eyes.run("rig", space.render(o, base / name))

    # A partial first view sees the length but cannot show the rise.
    o = space.scene(700, noise=0.25, third="oblique")
    del o["views"][0]["points"]["S"]
    partial = capture("partial", o)
    clean = capture("clean", space.scene(4))
    for r in (partial, clean):
        assert r["status"] == "checks_passed", r["issues"]
    refs = [r["receipt"] for r in (partial, clean)]
    length = {"id": "length", "ids": ["Q", "P"], "mm": 57}
    rise = {"id": "rise", "ids": ["R", "S"], "mm": 25}
    good = {"receipts": refs, "limit_mm": 0.5, "distances": [length, rise]}
    audit = eyes.run("cadcheck", good)
    assert audit["reason"] == "SCREEN_CONSISTENT", audit["comparisons"]
    assert audit["status"] == "review"
    brief = eyes.run("brief", {"receipt": audit["receipt"]})
    assert brief["scope"] == "comparison_only" and not brief["cad_write"]
    assert not brief["conditional_observations"] and not brief["flags"]
    rows = audit["comparisons"]
    assert [q["layer"] for q in rows] == ["map1", "map2", "map4", "map4"]
    observations = [
        q["mm"] for r in (partial, clean) for q in r["dimensions"]["lengths"]
    ]
    np.testing.assert_allclose(
        [q["distance_mm"] for q in rows], observations, atol=1e-8
    )
    folder = Path(audit["report"]).parent
    for i in range(1, 6):
        assert (folder / f"map{i}.png").stat().st_size > 0
    with (folder / "comparison.csv").open(encoding="utf8", newline="") as stream:
        assert [(q["id"], q["layer"], q["state"]) for q in csv.DictReader(stream)] == [
            (q["id"], q["layer"], "within_screen") for q in rows
        ]

    # Re-evaluate exactly the same observations against different design dimensions.
    edited = dict(good, distances=[dict(length, mm=56), dict(rise, mm=26)])
    changed = eyes.run("cadcheck", edited)
    assert changed["reason"] == "CHECK_DISCREPANCIES"
    assert [q["state"] for q in changed["comparisons"]] == ["flag"] * 4
    assert len(changed["agent"]["flags"]) == 4 and not changed["agent"]["cad_write"]
    np.testing.assert_allclose(
        [
            b["distance_delta_mm"] - a["distance_delta_mm"]
            for a, b in zip(rows, changed["comparisons"], strict=True)
        ],
        [1, -1, 1, -1],
        atol=1e-8,
    )
    fine = eyes.run("cadcheck", dict(good, limit_mm=0.1, receipts=refs[1:]))
    assert all(q["state"] == "control_too_coarse" for q in fine["comparisons"])

    # A nominal halfway between captures can hide a change if deltas are averaged.
    with patch.dict(space.PART, Q=[29.64, -3, 14]):
        altered = capture("altered", space.scene(21))
    conflict = eyes.run(
        "cadcheck",
        dict(
            good,
            receipts=[refs[1], altered["receipt"]],
            distances=[dict(length, mm=57.32), rise],
        ),
    )
    assert conflict["reason"] == "CHECK_DISCREPANCIES"
    assert conflict["conflicts"] == ["length"]
    assert [q["state"] for q in conflict["comparisons"]] == [
        "view_conflict",
        "within_screen",
    ] * 2

    failed = capture("shrink", space.scene(mode="shared_print"))
    assert not failed["dimensions"]["lengths"]
    reject(dict(good, receipts=[failed["receipt"]]), "Rig controls failed")
    other = space.scene(63)
    for v in other["views"]:
        v["state"] = "open"
    alt = capture("open", other)
    reject(
        dict(good, receipts=[refs[0], alt["receipt"]]), "same physical assembly state"
    )
    reject(dict(good, receipts=[refs[0], refs[0]]), "photo")
    reject(dict(good, distances=[dict(length, ids=["P", "S"])]), "requested distance")
    reject(
        dict(good, distances=[length, dict(length, id="dup", ids=["P", "Q"])]),
        "Repeated distance",
    )
    reject(dict(good, distances=[dict(length, mm=0)]), "positive reference length")
    reject(dict(good, holes=[{"id": "bore"}]), "landmark distances only")
    print(
        "Two checked captures, five images, changed CAD, repeat disagreement and invalid rig comparisons passed"
    )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run(Path(tmp))
