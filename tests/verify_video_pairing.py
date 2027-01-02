"""Replay shape ranking and check its independence from reported dimensions."""

import json
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import video_frames
from video_pairing import rank

tool = np.array(
    [
        [0, 0],
        [34, 0],
        [34, 32],
        [70, 32],
        [70, 21],
        [126, 21],
        [126, 52],
        [94, 52],
        [94, 65],
        [55, 65],
        [55, 48],
        [16, 48],
        [16, 21],
        [0, 21],
    ],
    float,
)
decoy = np.array(
    [[0, 0], [126, 0], [126, 12], [12, 12], [12, 52], [126, 52], [126, 65], [0, 65]],
    float,
)
bar = np.array([[0, 0], [240, 0], [240, 12], [0, 12]], float)


def rotate(p, angle):
    a = np.deg2rad(angle)
    c, s = np.cos(a), np.sin(a)
    return p @ [[c, -s], [s, c]]


def report(root, polygons, hands=(), clipped=(), rings=()):
    root.mkdir(parents=True, exist_ok=True)
    views = []
    samples = []
    for i, poly in enumerate(polygons):
        views.append(
            {
                "frame": i,
                "time_s": i / 30,
                "original": f"f{i}.png",
                "overlay": f"o{i}.jpg",
            }
        )
        samples.append(
            {
                "frame": i,
                "polygon": np.rint(poly + [280, 210]).astype(int).tolist(),
                "hand_near": i in hands,
                "clipped": i in clipped,
            }
        )
    a = {
        "id": "A0001",
        "first": 0,
        "last": len(views) - 1,
        "geometry": "shape.json",
        "views": views,
    }
    geometry = {
        "samples": samples,
        "measurements": [
            {"frame": i, "feature": "ring_outer_major", "value": 100} for i in rings
        ],
    }
    (root / "shape.json").write_text(json.dumps(geometry), encoding="utf8")
    return {
        "products": [{"id": "Product_001", "appearances": [a]}],
        "frames": len(views),
        "details": [],
    }


def exercise(base):
    left = base / "a"
    right = base / "b"
    rng = np.random.default_rng(1975)
    counts = [0, 0, 0]
    for j in range(24):
        flip = bool(j % 2)
        shape = tool + rng.normal(0, 2, tool.shape)
        source = report(left, [shape])
        actual = (
            shape
            * [1.0 + float(rng.uniform(-0.1, 0.1)), -1 if flip else 1]
            * rng.uniform(0.8, 1.8)
        )
        actual = rotate(actual, rng.uniform(-180, 180))
        distractor = rotate(decoy * [rng.uniform(0.95, 1.3), 1], rng.uniform(-180, 180))
        other = report(right, [distractor, actual])
        result = rank(left, source, right, other)
        pair = result["pairs"][0]
        counts[0] += bool(pair["right"]["frame"] == 1)
        counts[1] += bool(pair["reflection"] == flip)
        counts[2] += int(pair["baseline_rank"] == 1)
    print("Correct of 24: silhouette, mirror flag, aspect-only", counts)
    assert counts[:2] == [24, 24] and counts[2] < counts[0]

    source = report(left, [tool], rings=[0])
    other = report(right, [tool] * 4, rings=[0, 1, 3], hands=[1], clipped=[3])
    scores = rank(left, source, right, other)
    assert scores["pairs"][0]["right"]["frame"] == 0
    assert all(p["score"] < 1 for p in scores["pairs"][1:])
    assert not scores["same_state_verified"] and not scores["identity_verified"]
    assert scores["conditional_observations"] == [] and not scores["cad_write"]
    assert "IDENTITY_UNCONFIRMED" in scores["warnings"]
    assert {"RING_VISIBILITY_DIFFERS", "CLIPPED", "HAND_NEAR"}.issubset(
        {f for p in scores["pairs"] for f in p["flags"]}
    )
    # Mutation test. Even a huge change in the compared measurement cannot
    # make views that happened to agree rank higher or lower.
    g = right / "shape.json"
    payload = json.loads(g.read_text(encoding="utf8"))
    payload["measurements"][0]["value"] = 1e6
    g.write_text(json.dumps(payload), encoding="utf8")
    assert rank(left, source, right, other) == scores
    # A symmetric photo of an unrelated instance remains ambiguous.
    source = report(left, [bar])
    other = report(right, [bar])
    symmetric = rank(left, source, right, other)
    assert "ORIENTATION_AMBIGUOUS" in symmetric["pairs"][0]["flags"]
    assert not symmetric["identity_verified"]
    # A distractor with a visibly different profile gets no strong match.
    other = report(right, [decoy])
    weak = rank(left, source, right, other)
    assert "NO_STRONG_OVERLAP" in weak["warnings"]
    assert "WEAK_OVERLAP" in weak["pairs"][0]["flags"]
    # Operator regions form a separate stream. Unassigned or missing
    # appearances must never get paired under a different product by default.
    for receipt in (source, other):
        d = {
            "product": "Product_001",
            "appearance": "A0001",
            "frame": 0,
            "time_s": 0,
            "original": "f0.png",
            "overlay": "region.jpg",
            "axes_deg": [27],
        }
        receipt["details"] = [
            dict(d, appearance=None),
            d,
            dict(d, product="Product_009"),
            dict(d, appearance="A0009"),
            dict(d, frame=23),
        ]
    ranked = rank(
        left, source, right, other, {"right_frame": 0, "left_product": "Product_001"}
    )
    assert ranked["compared"] == ranked["detail_compared"] == 1
    region = ranked["pairs"][-1]
    assert region["kind"] == "detail" and "MANUAL_REGIONS" in region["flags"]
    assert region["left"]["detail_index"] == region["right"]["detail_index"] == 1
    assert region["left"]["overlay"] == "region.jpg"
    other["details"][1]["axes_deg"] = [71]
    assert ranked == rank(left, source, right, other)
    assert len(rank(left, source, right, other, {"limit": 1})["pairs"]) == 1
    for bad in [
        {"left_frame": False},
        {"right_frame": 2},
        {"left_product": "missing"},
        {"limit": 0},
        {"limit": 101},
    ]:
        try:
            rank(left, source, right, other, bad)
        except ValueError:
            continue
        raise AssertionError(bad)
    other = report(right, [bar * 0])
    assert not rank(left, source, right, other)["pairs"]
    other["products"][0]["appearances"][0]["geometry"] = "../a/shape.json"
    try:
        rank(left, source, right, other)
    except ValueError:
        pass
    else:
        raise AssertionError("Accepted a shape outside the receipt")
    print("PASS control negatives and evidence invariance")


if __name__ == "__main__":
    video_frames.ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=video_frames.ROOT) as folder:
        exercise(Path(folder))
