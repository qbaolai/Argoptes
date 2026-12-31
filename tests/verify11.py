import tempfile, sys, struct
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sandbox = tempfile.TemporaryDirectory()
os.environ["ARGOPTES_DATA"] = sandbox.name
(Path(sandbox.name) / "Projects" / "Eyes10").mkdir(parents=True)
import eyes11 as e, eyes10
from eyes11 import np, cv, Path, json, save, run


def reject(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("Should reject")


with tempfile.TemporaryDirectory(dir=e.ROOT) as tmp:
    root = Path(tmp)
    e.ROOT = eyes10.ROOT = root
    rng = np.random.default_rng(12)
    a = rng.integers(0, 256, (240, 400, 3), dtype=np.uint8)
    b = np.roll(a, -20, axis=1)
    cam = root / "lens.json"
    cam.write_text(
        json.dumps(
            dict(
                K=[[400, 0, 200], [0, 400, 120], [0, 0, 1]],
                size=[400, 240],
                distortion=[0] * 5,
            )
        )
    )
    views = [
        dict(path=save(root, str(i) + ".png", img), camera=str(cam))
        for i, img in enumerate([a, b])
    ]
    opt = dict(
        views=views,
        R=np.eye(3).tolist(),
        T_mm=[-20, 0, 0],
        z_mm=[300, 500],
        disparities=64,
    )
    d = run("dense", opt)
    c = run("cloud", dict(ply=d["ply"], kind="plane", units="mm"))
    print("Stereo plane Z", c["model"]["point"][2], d["count"])
    assert abs(c["model"]["point"][2] - 400) < 1
    reject(lambda: run("dense", dict(opt, views=views[:1] * 2)))
    theta = np.arange(0, 2 * np.pi, 0.15)
    cyl = np.array(
        [[12 * np.cos(t), 12 * np.sin(t), z] for t in theta for z in range(0, 45, 5)]
    )
    r = run("cloud", dict(xyz=cyl.tolist(), kind="cylinder"))
    print("Cylinder", r["model"])
    assert abs(r["model"]["radius"] - 12) < 1e-5
    assert run(
        "cloud",
        dict(
            xyz=cyl.tolist(),
            kind="section",
            normal=[0, 0, 1],
            origin=[0, 0, 10],
            half_width=0.25,
        ),
    )["count"] == len(theta)
    q = rng.normal(size=(200, 3))
    s = run(
        "cloud",
        dict(xyz=(q / np.linalg.norm(q, axis=1)[:, None] * 8).tolist(), kind="sphere"),
    )
    assert abs(s["model"]["radius"] - 8) < 1e-6
    p = dict(
        views=views[:1],
        anchors=[
            [10, 10, 0, 0],
            [390, 10, 38, 0],
            [390, 230, 38, 22],
            [10, 230, 0, 22],
        ],
        checks=[[200, 120, 19, 11]],
        coplanar=True,
        points={"A": [100, 100], "B": [300, 100], "C": [100, 180], "D": [300, 180]},
    )
    p["points"].update(
        {
            str(i): [200 + 60 * np.cos(t), 120 + 60 * np.sin(t)]
            for i, t in enumerate(np.arange(8) * np.pi / 4)
        }
    )
    plane = run("plane", p)
    gs = [
        dict(id=k, kind=k, ids=ids)
        for k, ids in [
            ("gap", list("ABCD")),
            ("pcd", list("01234567")),
            ("pitch", list("A6B")),
            ("angle", list("ABAC")),
        ]
    ]
    g = run("gauge", dict(plane_report=plane["report"], gauges=gs, sigma_px=0.25))
    print("Gap", g["rows"][0])
    assert (
        abs(g["rows"][0]["value"]["gap_mm"] - 8) < 1e-6
        and 0 < g["rows"][0]["simulated_sd"]["gap_mm"] < 0.1
    )
    assert abs(g["rows"][1]["value"]["diameter_mm"] - 12) < 1e-4
    assert abs(g["rows"][2]["value"]["pitch_mm"] - 10) < 1e-4
    assert g["rows"][3]["value"]["acute_deg"] == 90

    def stl(size):
        file = root / f"{size}.stl"
        pts = [(-size, 0, -5), (size, 0, -5), (size, 0, 5), (-size, 0, 5)]
        with file.open("wb") as f:
            f.write(bytes(80) + struct.pack("<I", 2))
            for i in [1, 2]:
                f.write(
                    struct.pack("<12fH", 0, -1, 0, *pts[0], *pts[i], *pts[i + 1], 0)
                )
        return str(file)

    v = dict(
        path=views[0]["path"],
        outline=[[100, 70], [300, 70], [300, 170], [100, 170]],
        pose=[0, 0, 0, 200, 120, 10, 0],
        holdout=True,
        features=[
            dict(id="L", uv=[100, 120], xyz=[[-9, 0, 0], [-10, 0, 0], [-8, 0, 0]])
        ],
    )
    opt = dict(versions=[stl(9), stl(10), stl(8)], views=[v])
    h = run("audit", opt)["rows"][0]["history"]
    assert run("audit",opt)["review"]["selected_revision"] is None
    mixed = dict(opt,views=[dict(v,holdout=False),dict(v,path=views[1]["path"])],max_p95_px=2)
    verdict = run("audit",mixed)["review"]
    assert verdict["selected_revision"]==1 and verdict["status"]=="projection_checks_passed",verdict
    mixed["views"][1]["outline"]=[[110,70],[290,70],[290,170],[110,170]]
    verdict=run("audit",mixed)["review"]
    assert verdict["selected_revision"]==1 and "Holdout regression" in verdict["reasons"]
    assert h[1]["offsets_px"]["L"]==[0,0]
    print("Audit", [x["iou"] for x in h])
    assert h[1]["iou"] == 1 and h[2]["regressed"] == ["L", "outline"]
    reject(lambda: run("audit", dict(opt, views=[dict(v, pose=None)])))
    reject(lambda: run("audit", dict(opt, views=[v, v])))
    for i, view in enumerate(views):
        view.update(
            angle=[i * 30, 0],
            regions=[dict(id="A", roi=[[30, 20], [300, 180]], mode="clahe")],
        )
    ins = run("inspect", dict(views=views, targets=["A", "B"]))
    assert (
        ins["coverage"]["A"]["max_ray_angle_deg"] > 29
        and not ins["coverage"]["B"]["views"]
    )
    print("Eyes 11 OK")
