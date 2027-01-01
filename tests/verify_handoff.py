"""Full RC.15/16 path, including a perturbed CAD layout and a held-out pose."""

import copy
import json
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import verify_holes as plate
import verify_rig as space

import eyes11 as e
from cadcompare import match


def reject(fn):
    try:
        fn()
    except (ValueError, FileNotFoundError):
        return
    raise AssertionError("Invalid evidence accepted")


def plans():
    o = {
        "anchors": {"bar": [100, 0.01]},
        "readings": [
            {"region": "face", "feature": k, "px": p, "sd_px": sd}
            for k, p, sd in [("bar", 1000, 0.1), ("x", 500, 4), ("y", 300, 10)]
        ],
        "candidate_views": {"A": {"sd_mm": {"y": 0.1}}, "B": {"sd_mm": {"x": 0.07}}},
    }
    old = e.run("network", o)
    assert old["ranked_views"][0]["view"] == "A"
    o["goal"] = {"x": 1}
    target = e.run("network", o)
    assert target["ranked_views"][0]["view"] == "B"
    prior = target["goal_sd_mm"]
    after = target["ranked_views"][0]["goal_sd_after_success_mm"]
    assert prior > 0.39 and after < 0.07
    # Verify the predicted local reduction against actual error draws from the same assumed noise model.
    draws = np.random.default_rng(453).multivariate_normal(
        np.zeros(3), target["cov_mm2"], 20000
    )
    i = target["features"].index("x")
    noisy = draws[:, i] + np.random.default_rng(715).normal(0, 0.07, len(draws))
    posterior = draws[:, i] - prior**2 / (prior**2 + 0.07**2) * noisy
    assert abs(posterior.std() - after) < 0.002
    print("Goal SD, predicted and sampled after", prior, after, posterior.std())
    o["candidate_views"]["C"] = {"sd_mm": {"x": 0.01}, "visibility": 0.1, "seconds": 10}
    assert e.run("network", o)["ranked_views"][0]["view"] == "B"
    o["candidate_views"]["B"]["scale_fraction"] = 0.1
    assert e.run("network", o)["ranked_views"][0]["view"] == "C"
    reject(lambda: e.run("network", dict(o, goal={"bad": 1})))
    o["candidate_views"]["A"]["seconds"] = 0
    reject(lambda: e.run("network", o))


def run(base):
    base.mkdir(exist_ok=True)
    e.ROOT = base / "results"
    plans()
    receipts = []
    for i in (1, 4):
        folder = base / str(i)
        folder.mkdir()
        opt = plate.scene(folder, i, 0.1)
        r = e.run("holes", dict(opt, brief_only=True))
        assert not r["cad_write"] and len(r["conditional_observations"]) == 5
        receipt = r["receipt"]
        assert r == e.run("brief", {"receipt": receipt})
        receipts.append(receipt)
    holes = [
        {"id": "B" + str(i), "center_mm": [x, y], "diameter_mm": d}
        for i, (x, y, d) in enumerate(plate.TARGETS)
    ]
    dist = float(np.linalg.norm(plate.TARGETS[0, :2] - plate.TARGETS[2, :2]))
    good = {
        "receipts": receipts,
        "holes": holes,
        "limit_mm": 0.5,
        "match_mm": 4,
        "same_xy_frame": True,
        "distances": [{"id": "pitch", "ids": ["B0", "B2"], "mm": dist}],
    }
    r = e.run("cadcheck", good)
    assert r["reason"] == "SCREEN_CONSISTENT", r["comparisons"]
    assert len(r["comparisons"]) == 12
    bad = copy.deepcopy(good)
    bad["holes"][0]["diameter_mm"] += 1
    bad["holes"][1]["center_mm"][0] += 2
    bad["holes"][3]["center_mm"][1] += 9
    bad["distances"][0]["mm"] += 0.8
    r = e.run("cadcheck", bad)
    assert r["reason"] == "CHECK_DISCREPANCIES"
    assert {a["id"] for a in r["comparisons"] if a["state"] == "flag"} == {"B0", "B1"}
    assert sum(a["state"] == "design_conflict" for a in r["comparisons"]) == 2
    assert sum(a["state"] == "unassigned" for a in r["comparisons"]) == 2
    assert sum(a["state"] == "unobserved" for a in r["comparisons"]) == 2
    print(
        "CAD changed, displaced, missing, pitch and extra features flagged, both poses",
        r["review_path"],
    )
    reject(lambda: e.run("cadcheck", dict(good, same_xy_frame=False)))
    reject(lambda: e.run("cadcheck", dict(good, receipts=receipts[:1] * 2)))
    assert (
        e.run("cadcheck", dict(good, receipts=receipts[:1]))["reason"]
        == "SINGLE_OBSERVATION"
    )
    p = np.array([[-1.0, 0], [1.0, 0]])
    assert match(p, np.array([[0.0, -1], [0.0, 1]]), 4, 0.1) == ({}, {0, 1})
    assert match(p, np.array([[0.0, 0.0]]), 4, 0.1) == ({}, {0, 1})
    assert match(p, p[::-1], 4, 0.1) == ({0: 1, 1: 0}, set())
    assert match(p, np.empty((0, 2)), 4, 0.1) == ({}, set())
    obj = space.render(space.scene(), base / "rig")
    a = e.run("rig", obj)
    assert a["agent"]["scope"] == "checked_rig_only"
    z = e.run(
        "cadcheck",
        {
            "receipts": [a["receipt"]],
            "limit_mm": 0.5,
            "distances": [
                {"id": "length", "ids": ["P", "Q"], "mm": 57},
                {"id": "rise", "ids": ["R", "S"], "mm": 26},
            ],
        },
    )
    assert [q["state"] for q in z["comparisons"]] == ["within_screen", "flag"]
    reject(
        lambda: e.run(
            "cadcheck",
            {
                "receipts": [a["receipt"]],
                "limit_mm": 0.5,
                "distances": [{"id": "bypass", "ids": ["P", "R"], "mm": 22}],
            },
        )
    )
    import cv2 as cv

    src = Path(opt["views"][0]["path"])
    alt = src.with_name("nudge.png")
    pix = cv.imread(str(src))
    pix[0, 0, 0] ^= 1
    cv.imwrite(str(alt), pix)
    nudged = copy.deepcopy(opt)
    nudged["views"][0]["path"] = str(alt)
    rr = e.run("holes", nudged)
    reject(
        lambda: e.run("cadcheck", dict(good, receipts=[receipts[-1], rr["receipt"]]))
    )
    # Verify dependency chain even for a previously computed derived comparison.
    p = Path(receipts[0]["report"])
    reject(lambda: e.run("brief", {"receipt": dict(receipts[0], sha256="0" * 64)}))
    for f in [
        p,
        p.with_name("edges.csv"),
        p.with_name("Review.html"),
        p.with_name("map1.png"),
        Path(json.loads(p.read_text(encoding="utf8"))["input"]["views"][0]["path"]),
    ]:
        raw = f.read_bytes()
        try:
            f.write_bytes(raw + b"changed")
            reject(lambda: e.run("brief", {"receipt": r["receipt"]}))
        finally:
            f.write_bytes(raw)
    assert e.run("brief", {"receipt": r["receipt"]})["reason"] == "CHECK_DISCREPANCIES"
    print("Scope, receipts, ambiguous matching and modified evidence passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
