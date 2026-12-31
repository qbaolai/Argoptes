import sys, tempfile, json, subprocess
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sandbox = tempfile.TemporaryDirectory()
os.environ["ARGOPTES_DATA"] = sandbox.name
(Path(sandbox.name) / "Projects" / "Eyes10").mkdir(parents=True)
from eyes10 import *


def fail(f):
    try:
        f()
    except ValueError:
        return
    raise AssertionError("expected rejection")


with tempfile.TemporaryDirectory(dir=ROOT.parent) as temp:
    temp = Path(temp)
    K = np.array([[800.0, 0, 400], [0, 800, 300], [0, 0, 1]])
    cam = temp / "cal.json"
    cam.write_text(json.dumps(dict(K=K.tolist(), distortion=[0] * 5, size=[800, 600])))
    Vs = []
    for i, tx in enumerate([0, -90, -1]):
        im = np.full((600, 800, 3), 160 + i, np.uint8)

        def uv(x, y, z):
            return [400 + 800 * (x + tx) / (500 + z), 300 + 800 * y / (500 + z)]

        def row(x, y, z):
            return uv(x, y, z) + [x, y, z]

        Vs.append(
            dict(
                path=save(temp, str(i) + ".png", im),
                camera=str(cam),
                anchors=[
                    row(x, y, z) for x in (-60, 60) for y in (-70, 70) for z in (0, 50)
                ],
                checks=[row(20, 5, 10)],
                points={"A": uv(0, 0, 0), "B": uv(30, 40, 0)},
            )
        )
    o = dict(views=Vs[:2], lengths=[["A", "B"]])
    res = spatial(o, temp)
    assert abs(res["lengths"][0]["mm"] - 50) < 0.001 and not res["issues"], res
    assert len(spatial(dict(views=Vs[::2]), temp)["rejected"]) == 2
    fail(lambda: spatial(dict(views=Vs[:1] * 2), temp))
    from bundle import bundle
    rigid = [dict(v,state="closed") for v in Vs[:2]]
    rigid[1] = dict(rigid[1],points={**rigid[1]["points"],"B":[304.2,364]})
    refined = bundle(dict(o,views=rigid),temp)
    assert abs(refined["candidate_dimensions"]["lengths"][0]["mm"]-50)<.3
    assert len(refined["views"])==2
    fail(lambda:bundle(dict(o,views=[rigid[0],dict(rigid[1],state="open")]),temp))
    fail(lambda:bundle(dict(o,views=[rigid[0],dict(rigid[1],checks=[])]),temp))
    Vs[1]["checks"][0][0] += 10
    fail(lambda: spatial(o, temp))
    pts = {str(k): [400 + 100 * np.cos(k), 300 + 100 * np.sin(k)] for k in range(6)}
    o = dict(
        views=Vs[:1],
        anchors=[
            [100, 100, 0, 0],
            [700, 100, 60, 0],
            [700, 500, 60, 40],
            [100, 500, 0, 40],
        ],
        checks=[[400, 300, 30, 20]],
        points=pts,
        circles=[list(pts)],
        coplanar=True,
    )
    res = plane(o, temp)
    assert abs(res["circles"][0]["diameter_mm"] - 20) < 1e-5 and not res["issues"]
    o["checks"][0][2] += 3
    assert plane(o, temp)["status"] == "review"
    fail(lambda: plane(dict(o, checks=o["anchors"][:1]), temp))
    print("Geometry OK")

    from sensors10 import board, detect, markers
    import xml.etree.ElementTree as ET

    boardim = np.full((1188, 840, 3), 255, np.uint8)
    for node in ET.parse(board(temp)["target"]).getroot():
        if node.get("width") == "4":
            x, y = [int(node.get(k)) * 4 for k in ("x", "y")]
            boardim[y : y + 16, x : x + 16] = 0
    cv.circle(boardim, (420, 600), 80, (0, 0, 0), -1)
    assert len(markers(boardim)) == 8
    crop, rings, lines = detect(boardim, [[200, 300], [600, 900]])
    assert len(rings) == 1 and abs(rings[0]["axes"][0] - 160) < 2
    H = cv.getPerspectiveTransform(
        np.float32([[0, 0], [839, 0], [839, 1187], [0, 1187]]),
        np.float32([[80, 100], [785, 60], [820, 1110], [20, 1080]]),
    )
    path = save(
        temp,
        "skew.png",
        cv.warpPerspective(boardim, H, (840, 1188), borderValue=(255, 255, 255)),
    )
    from sensors10 import auto

    v = dict(path=path)
    pts = transform(np.array([[320, 600], [520, 600]]), H)
    ret = plane(
        dict(
            views=[v], **auto(v), points=dict(A=pts[0], B=pts[1]), lengths=[["A", "B"]]
        ),
        temp,
    )
    print("Tilted target", ret["lengths"], ret["check_errors_mm"])
    assert abs(ret["lengths"][0]["mm"] - 50) < 0.3 and max(ret["check_errors_mm"]) < 0.5
    print("Target + candidates OK")
    v["roi"] = [[250, 350], [600, 800]]
    result = plane(dict(views=[v], **auto(v), selected=["E1"], coplanar=True), temp)
    print("Auto diameter", result["circles"][0]["diameter_mm"])
    assert (
        abs(result["circles"][0]["diameter_mm"] - 40) < 0.5
        and result["status"] == "review"
    )
    assert "Uncorrected lens" in result["issues"]
    fail(
        lambda: plane(
            dict(
                views=[v],
                anchors=[[50 * i, 50 * i, i, i] for i in range(1, 5)],
                points={"a": [50, 50]},
            ),
            temp,
        )
    )
    print("End-to-end OK")
