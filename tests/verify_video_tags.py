"""Identity regressions with in-memory observations and physical marker images."""

import sys
from pathlib import Path

import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from video_scene import Tracker, associate, consolidate, detect, handoff


def item(tag=None, x=100):
    row = {
        "bbox": [x, 110, 158, 95],
        "area": 11500,
        "color": [190, 60, 115],
        "aspect": 1.67,
        "fill": 0.9,
        "hand_near": True,
        "score": 95,
    }
    if tag is not None:
        row["tag"] = tag
    return row


def track(schedule, stills=False):
    tracker = Tracker()
    frames = []
    for i, items in enumerate(schedule):
        t = None if stills else i / 60
        hints = {"grid": True, "hand": 0.2}
        frames.append(dict(hints, time_s=t))
        tracker.add(i, t, items, hints)
    segments, _ = consolidate(tracker.result(len(schedule)))
    associate(segments, frames)
    return handoff(segments, frames)


def colours(schedule, hand=False, tag=None):
    tracker = Tracker()
    for i, colour in enumerate(schedule):
        detection = dict(item(tag), color=colour, hand_near=hand)
        tracker.add(i, i / 30, [detection], {"grid": True, "hand": 0.25 if hand else 0})
    return tracker.result(len(schedule))


green = [56, 162, 36]
blue = [150, 146, 34]
swap = [green] * 4 + [blue] * 4
two = colours(swap)
assert len(two) == 2 and two[1]["boundary"] == "appearance_colour_change"
assert two[0]["last"] == 3 and two[1]["first"] == 4
assert len(colours([green] * 4 + [[28, 81, 18]] * 4)) == 1
assert len(colours([green] * 4 + [blue] + [green] * 4)) == 1
assert len(colours(swap, hand=True)) == 1
assert len(colours(swap, tag=43)) == 1


for stills in (False, True):
    aba = track([[item(t)] for t in (42, 43, 42)], stills)
    assert len(aba) == 3 and aba[0]["product"] == aba[2]["product"] != aba[1]["product"]
    assert all(s["identity"] == "physical_tag" for s in aba)
    assert [(s["first"], s["last"]) for s in aba] == [(0, 0), (1, 1), (2, 2)]


# Missing IDs should never reset an existing track to an unknown identity.
hidden = track(
    [[item(t)] for t in (42, 42, 42, None, None, 43, 43, 43, None, 42, 42, 42)]
)
assert len(hidden) == 3 and hidden[0]["product"] == hidden[2]["product"]
assert hidden[0]["product"] != hidden[1]["product"]
for s in hidden:
    assert {r["tag"] for r in s["rows"] if "tag" in r} == {s["tag"]}
# Even uncorroborated tags must prevent a hand-based join across products.
weak = track([[item(t)] for t in (42, None, None, 43, None, None)])
assert len(weak) == 2 and all(
    not s.get("identity") and not s.get("joins") for s in weak
)


# A late collision must block earlier and later links, including a weak duplicate.
colliding = track(
    [
        [item(42)],
        [item(43)],
        [item(42)],
        [item(43)],
        [item(42), item(42, 380)],
        [item(42)],
        [item(42)],
        [item(42)],
    ]
)
hits = [s for s in colliding if any(r.get("tag") == 42 for r in s["rows"])]
assert len(hits) == 4 and all(s["identity"] == "tag_collision" for s in hits)
assert len({s["product"] for s in hits}) == len(hits)
others = [s for s in colliding if s not in hits]
assert len(others) == 2 and all(s["identity"] == "physical_tag" for s in others)
assert len({s["product"] for s in others}) == 1

# Reject mixed observations from a previously assembled sequence as well.
mixed = [
    {"product": "Product_001", "rows": [item(42), item(43)], "first": 0, "last": 1},
    {"product": "Product_002", "rows": [item(42)], "first": 2, "last": 2},
]
associate(mixed, [])
assert all(s["identity"] == "tag_collision" for s in mixed)


def tagged(tags):
    image = np.full((360, 640, 3), 246, np.uint8)
    cv.rectangle(image, (100, 115), (550, 245), (190, 60, 115), -1)
    dictionary = cv.aruco.getPredefinedDictionary(cv.aruco.DICT_4X4_50)
    for i, tag in enumerate(tags):
        x = 200 + i * 220
        cv.rectangle(image, (x - 43, 137), (x + 43, 223), (255, 255, 255), -1)
        image[150:210, x - 30 : x + 30] = cv.aruco.generateImageMarker(
            dictionary, tag, 60
        )[:, :, None]
    found, _ = detect(image, {"identity_tags": [42, 43]})
    assert len(found) == 1
    return found[0]


assert tagged([42])["tag"] == 42
for pair in ([42, 43], [42, 42]):
    row = tagged(pair)
    assert row["tag_conflict"] and row["conflicting_tags"] == pair and "tag" not in row
    results = track([[item(42)], [row], [item(42)]], stills=True)
    assert len(results) == 3
    assert all(s["identity"] == "tag_collision" for s in results)
    assert len({s["product"] for s in results}) == 3

print(
    "Tag safety PASS. Rapid returns, hidden IDs, split tracks, late collisions, mixed and duplicate tags."
)
