"""Video metrology on in-memory ChArUco scenes with known geometry."""

import json
import sys
from pathlib import Path

import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import video_metric as vm

MODEL = cv.aruco.CharucoBoard(
    (7, 10), 24, 16, cv.aruco.getPredefinedDictionary(cv.aruco.DICT_4X4_50)
)
BOARD = MODEL.generateImage((1680, 2400))
W, H = 1400, 1160
K = np.array([[2200, 0, (W - 1) / 2], [0, 2200, (H - 1) / 2], [0, 0, 1.0]])
RECT = np.array([[50, 99], [118, 99], [118, 141], [50, 141]], float)
BASE = {"verified_plane": True, "print_verified": True}


def scene(i, rx, ry, depth, height=0):
    R = cv.Rodrigues(np.array([rx, ry, 0.06], float))[0]
    t = np.array([0, 0, depth]) - R @ np.array([84, 120, 0])
    T = K @ np.column_stack([R, t])
    P = T[:, [0, 1, 3]] @ np.array([[0.1, 0, 0.05], [0, 0.1, 0.05], [0, 0, 1.0]])
    img = cv.warpPerspective(BOARD, P, (W, H), borderValue=230)
    im = cv.cvtColor(img, cv.COLOR_GRAY2BGR)

    def project(xy, z):
        q = np.c_[xy, np.full(len(xy), -z), np.ones(len(xy))] @ T.T
        return q[:, :2] / q[:, 2, None]

    uv = project(RECT, height)
    cv.fillConvexPoly(im, np.rint(uv).astype(np.int32), (120, 95, 45))
    pts = project([[60, 114], [108, 128]], height)
    for p in pts:
        cv.circle(im, tuple(np.rint(p).astype(int)), 3, (240, 245, 250), -1)
    cal = vm.board(im, {})
    return {
        "image": im,
        "polygon": uv.tolist(),
        "time_s": i / 12,
        "frame": i,
        "calibration": cal,
        "landmarks": dict(zip(("A", "B"), pts.tolist())),
    }


def opts(samples):
    return {
        "tracks": {str(s["frame"]): s["landmarks"] for s in samples},
        "verified_static": True,
        "camera_matrix": K.tolist(),
        "undistorted": True,
        "lengths": [["A", "B"]],
        "print_verified": True,
        "sd_px": 0.25,
    }


poses = [(0, 0.1, -0.34, 585), (1, -0.19, 0.27, 635), (2, 0.31, 0.04, 690)]
plane = [scene(*pose) for pose in poses]
raised = [scene(*pose, 32) for pose in poses]


def run(samples, options):
    out = vm.measure(samples, options)
    json.dumps(out, allow_nan=False)
    return out


for sample in plane + raised:
    cal = sample["calibration"]
    assert cal["valid"] and cal["marker_count"] >= 20
    assert not set(map(tuple, cal["used_mm"])).intersection(map(tuple, cal["check_mm"]))
    assert cal["holdout_mm"] < 0.20
assert vm.board(plane[0]["image"], {"board": False}) is None
assert vm.board(np.zeros_like(plane[0]["image"]), {}) is None
partial = BOARD.copy()
partial[480:] = 230
partial_cal = vm.board(partial, {})
assert partial_cal["valid"] and partial_cal["source"] == "charuco_tags"
assert len(partial_cal["check_mm"]) % 4 == 0
assert not run(plane, {})["conditional_observations"]
assert not run(plane, {"verified_plane": True})["conditional_observations"]
assert not run(plane, {"print_verified": True})["conditional_observations"]
assert not run(raised, BASE)["conditional_observations"]
assert not run(plane, dict(BASE, moving=True))["conditional_observations"]
assert not run([dict(plane[0], native_refined=False)], BASE)["conditional_observations"]
assert not run([dict(plane[0], clipped=True)], BASE)["conditional_observations"]
assert not run([dict(plane[0], hand_near=True)], BASE)["conditional_observations"]
assert not run([dict(plane[0], pixel_scale=[4, 4])], BASE)["conditional_observations"]
outside = dict(plane[0], polygon=[[20, 60], [45, 60], [45, 100], [20, 100]])
assert "OUTSIDE_REFERENCE_HULL" in run([outside], BASE)["warnings"]
assert not run([outside], BASE)["conditional_observations"]
observed = run(plane, BASE)
assert len(observed["conditional_observations"]) == 6
expected = {"length": 68, "width": 42}
plane_errors = []
for r in observed["conditional_observations"]:
    assert r["scope"] == "verified_plane"
    plane_errors.append(abs(r["value"] - expected[r["feature"]]))
    xy = vm.image_to_plane(plane[r["frame"]]["calibration"], r["endpoints"])
    assert abs(r["value"] - np.linalg.norm(xy[1] - xy[0])) < 1e-5
assert max(plane_errors) < 0.1

features = {
    str(s["frame"]): [
        {"id": "slot", "a": s["landmarks"]["A"], "b": s["landmarks"]["B"]}
    ]
    for s in plane
}
named = run(plane, dict(BASE, features=features))
slot = [r for r in named["conditional_observations"] if r["feature"] == "slot"]
assert len(slot) == 3 and max(abs(r["value"] - 50) for r in slot) < 0.1
unconfirmed = run(plane, {"features": features})
assert not unconfirmed["conditional_observations"]
assert {r["scope"] for r in unconfirmed["measurements"] if r["feature"] == "slot"} == {
    "board_projection",
    "image_segment",
}
malformed = json.loads(json.dumps(features))
malformed["0"][0]["a"][0] += 15
recheck = run(plane, dict(BASE, features=malformed))
assert {r["feature"] for r in recheck["conditional_observations"]} == {
    "length",
    "width",
}
malformed["0"][0]["a"] = [5, 5]
assert (
    "FEATURE_OUTSIDE_APPEARANCE"
    in run(plane, dict(BASE, features=malformed))["warnings"]
)

# Move only a validation point. Training must be unchanged even on failure.
cal = plane[0]["calibration"]
fit = np.c_[cal["used_px"], cal["used_mm"]]
checks = np.c_[cal["check_px"], cal["check_mm"]]
checks[0, 0] += 10
failed = vm._plane(fit, checks, (H, W), 0.5, "charuco")
assert not failed["valid"] and failed["holdout_mm"] > 1
assert np.allclose(failed["H"], cal["H"])
assert not run([dict(plane[0], calibration=failed)], BASE)["conditional_observations"]
assert vm._plane(fit, np.vstack((checks, fit[:1])), (H, W), 0.5, "charuco") is None

# A smooth, spatially varying synthetic warp. Withhold the same IDs throughout.
xy = np.mgrid[1:7, 1:10].reshape(2, -1).T * 24.0
q = xy + np.c_[np.sin(xy[:, 1] / 27.0), np.cos(xy[:, 0] / 20.0)] * 0.45
uv = (q + [14, 14]) * 9
rows = np.c_[uv, xy]
hold = np.arange(len(xy)) % 4 == 1
warped = vm._plane(rows[~hold], rows[hold], (2500, 2000), 0.5, "charuco")
assert warped["distortion"] and warped["valid"]
assert warped["linear_holdout_mm"] > 0.5 and warped["holdout_mm"] < 0.2
assert np.allclose(
    vm.plane_to_image(warped, vm.image_to_plane(warped, uv)), uv, atol=1e-5
)
rows[hold, 0] += 6
bad = vm._plane(rows[~hold], rows[hold], (2500, 2000), 0.5, "charuco")
assert bad["warp"] == warped["warp"] and not bad["valid"] and not bad["nominal"]

# The spatial holdout is the final view. Solve before reading its target pixels.
cfg = opts(raised)
out = run(raised, cfg)
assert len(out["conditional_observations"]) == 1
span = out["conditional_observations"][0]
assert span["scope"] == "verified_static" and abs(span["value"] - 50) < 0.1
assert span["frame"] == 2 and span["fit_frames"] == [0, 1]
assert abs(out["spatial"]["points_mm"]["A"][2] + 32) < 0.2
assert not out["independent_physical_validation"]
assert "PROJECTION_SPREAD" in out["warnings"]
assert "ELEVATED_LANDMARKS" in run(raised, dict(cfg, verified_plane=True))["warnings"]
for flag in ("print_verified", "verified_static", "undistorted"):
    assert not run(raised, dict(cfg, **{flag: False}))["conditional_observations"]
assert not run(raised, dict(cfg, moving=True))["conditional_observations"]
assert not run(raised, dict(cfg, sd_px=3.0))["conditional_observations"]
assert not run(raised[:2], cfg)["conditional_observations"]
inferred = opts(raised)
del inferred["camera_matrix"]
result = run(raised, inferred)
assert abs(result["spatial"]["camera_matrix"][0][0] - 2200) < 80
assert not result["conditional_observations"]
corrupt = json.loads(json.dumps(cfg))
corrupt["tracks"]["2"]["A"][0] += 6
rejected = run(raised, corrupt)
assert not rejected["conditional_observations"]
assert "SPATIAL_CHECK_FAILED" in rejected["warnings"]
assert (
    rejected["spatial"]["checks"]["A"]["fit_max_px"]
    == out["spatial"]["checks"]["A"]["fit_max_px"]
)
repeat = [raised[0], raised[1], dict(raised[0], frame=2)]
assert not run(repeat, opts(repeat))["conditional_observations"]
repeat = [raised[0], dict(raised[0], frame=1), raised[2]]
assert "WEAK_TRIANGULATION" in run(repeat, opts(repeat))["warnings"]
unverified = [
    scene(0, 0.12, -0.10, 620),
    scene(1, 0.12, 0.10, 620),
    scene(2, 0.22, 0.0, 620),
]
auto = run(
    unverified,
    {"verified_static": True, "camera_matrix": K.tolist(), "undistorted": True},
)
assert (
    not auto["conditional_observations"]
    and "AUTOMATIC_TRACK_IDS_UNVERIFIED" in auto["warnings"]
)

# A short unobserved interval interpolated from both directions stays diagnostic.
gap = [
    scene(0, 0.14, -0.15, 610),
    scene(1, 0.14, -0.14, 612),
    scene(2, 0.14, -0.13, 614),
]
gap[1]["calibration"] = None
bridged = run(gap, BASE)
assert bridged["geometry"][1]["bridge"]["bracket"] == [0, 2]
assert all(r["frame"] != 1 for r in bridged["conditional_observations"])
assert gap[1]["calibration"] is None
gap[1]["time_s"] = None
assert "NO_PLANE_REFERENCE" in run(gap, BASE)["warnings"]

# Ruler checks are local to the observed row, disjoint from queried endpoints.
im = np.full((1000, 1400, 3), 235, "uint8")
for j in range(-40, 41):
    x = 700 + 14 * j
    cv.rectangle(
        im, (x - 2, 420), (x + 2, 420 + (65 if j % 10 == 0 else 30)), (10, 10, 10), -1
    )
rule = {
    "polygon": [[400, 405], [1220, 405], [1220, 490], [400, 490]],
    "frame": 0,
    "image": im,
    "calibration": None,
    "time_s": None,
}


def seg(a, b):
    return {"a": [700 + 14 * a, 420], "b": [700 + 14 * b, 420], "mm": b - a}


v = {
    "tick_mm": 1,
    "numbered_spans": [seg(-35, -15)],
    "segments": [seg(4, 34), seg(-35, -15)],
}
ruler = {"rulers": {"0": v}}
proposal = run([rule], BASE)
assert not proposal["conditional_observations"]
assert all(row["unit"] == "px" for row in proposal["measurements"])
ticks = proposal["auto_ruler"][0]
assert ticks["scope"] == "unscaled_ticks" and len(ticks["ticks_px"]) >= 70
assert abs(ticks["median_step_px"] - 14) < 0.5
assert max(abs(np.asarray(ticks["ticks_px"])[:, 1] - 420)) < 3
assert not run([rule], {"auto_ruler": False})["auto_ruler"]
assert not run([dict(rule, image=im * 0)], {})["auto_ruler"]
other = dict(rule, polygon=[[400, 405], [700, 405], [700, 490], [400, 490]])
assert not run([other], ruler)["conditional_observations"]
assert not run([dict(rule, hand_near=True)], ruler)["conditional_observations"]
result = run([rule], ruler)
assert "REUSED_ENDPOINT" in result["warnings"]
assert len(result["conditional_observations"]) == 1
assert abs(result["conditional_observations"][0]["value"] - 30) < 0.01
v["tick_mm"] = 0.5
assert not run([rule], ruler)["conditional_observations"]
del v["tick_mm"]
assert not run([rule], ruler)["conditional_observations"]
v["numbered_spans"].append(seg(8, 28))
assert abs(run([rule], ruler)["conditional_observations"][0]["value"] - 30) < 0.01


# Deterministic random landmarks with independent noise for repeated static trials.
rng = np.random.default_rng(196)
errors = []
blocked = 0
for _ in range(48):
    noisy = json.loads(json.dumps(cfg))
    for marks in noisy["tracks"].values():
        for k, p in marks.items():
            marks[k] = (p + rng.normal(0, 0.25, 2)).tolist()
    trial = run(raised, noisy)
    if trial["conditional_observations"]:
        errors.append(abs(trial["conditional_observations"][0]["value"] - 50))
    noisy["tracks"]["2"]["B"][1] += 7
    blocked += int(not run(raised, noisy)["conditional_observations"])
assert len(errors) >= 40 and np.percentile(errors, 95) < 0.35 and blocked == 48
print(
    f"Video metric PASS. Synthetic plane max {max(plane_errors):.4f} mm. "
    f"Static 50 mm, 0.25 px noise, retained {len(errors)}/48, "
    f"P95 {np.percentile(errors, 95):.4f} mm. Shifted holdouts blocked {blocked}/48."
)


def warp_trials(smooth, noise):
    generator = np.random.default_rng(621)
    results = []
    for i in range(64):
        R = cv.Rodrigues(generator.uniform(-0.35, 0.35, 3))[0]
        depth = generator.uniform(575, 701)
        T = K @ np.column_stack(
            [R, np.array([0, 0, depth]) - R @ np.array([84, 120, 0])]
        )
        amplitude = generator.uniform(0.15, 0.6) if smooth else 0
        wave = generator.uniform(20, 42, 2)
        phase = generator.uniform(0, 2 * np.pi, 2)
        target = xy + amplitude * np.sin(xy[:, ::-1] / wave + phase)
        t = np.c_[target, np.zeros(len(target)), np.ones(len(target))] @ T.T
        uv = t[:, :2] / t[:, 2:] + generator.normal(0, noise, (len(t), 2))
        hold = (np.arange(len(xy)) + i) % 4 == 1
        rows = np.c_[uv, xy]
        candidate = vm._plane(rows[~hold], rows[hold], (H, W), 0.5, "charuco")
        assert candidate
        results.append(
            [
                candidate["linear_holdout_mm"],
                candidate["holdout_mm"],
                candidate["valid"],
            ]
        )
    before, after, passed = np.array(results).T
    print(
        f"Smooth={smooth} noise={noise} px. Mean max check {before.mean():.5f} -> "
        f"{after.mean():.5f} mm. Worse {(after > before + 1e-5).sum()}/64. Valid {int(passed.sum())}/64."
    )
    return before, after, passed


before, after, passed = warp_trials(True, 0.1)
assert after.mean() < 0.6 * before.mean() and passed.sum() >= 60
before, after, passed = warp_trials(False, 0.4)
# A local model can still lose to plain projective geometry on pure noise.
assert (after - before).max() < 0.06 and passed.sum() >= 58
assert not warp_trials(False, 1.25)[2].any()
