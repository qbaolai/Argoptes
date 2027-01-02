"""Read-only checks on local Argoptes reports. No project selection or camera access."""

import argparse, hashlib, json, subprocess, sys, tomllib
from pathlib import Path
import os, shutil

ROOT = Path(__file__).resolve().parents[3]
record = Path(__file__).resolve().parents[1] / "install.json"
installed = (
    json.loads(record.read_text("utf8"))["executable"] if record.exists() else None
)
exe = (
    os.getenv("ARGOPTES_EXE")
    or installed
    or (
        ROOT / "Argoptes.exe"
        if (ROOT / "Argoptes.exe").exists()
        else shutil.which("Argoptes")
    )
)
cmd = [str(exe)] if exe else [sys.executable, str(ROOT / "src/app.py")]


def digest(p):
    with Path(p).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def doctor():
    def msg(i, method, params):
        a = dict(jsonrpc="2.0", method=method, params=params)
        if i:
            a["id"] = i
        return json.dumps(a) + "\n"

    req = (
        msg(
            1,
            "initialize",
            dict(
                protocolVersion="2025-03-26",
                capabilities={},
                clientInfo=dict(name="doctor", version="1"),
            ),
        )
        + msg(None, "notifications/initialized", {})
        + msg(2, "tools/list", {})
    )
    from threading import Timer

    with subprocess.Popen(
        cmd + ["--mcp"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as proc:
        timer = Timer(25, proc.kill)
        timer.start()
        try:

            def send(payload, idx):
                proc.stdin.write(payload.encode())
                proc.stdin.flush()
                for line in proc.stdout:
                    a = json.loads(line)
                    if a.get("id") == idx:
                        return a["result"]
                raise RuntimeError("No MCP response")

            hello, rest = req.split("\n", 1)
            send(hello + "\n", 1)
            names = {t["name"] for t in send(rest, 2)["tools"]}
        finally:
            proc.stdin.close()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()
            timer.cancel()
    need = {
        "eyes",
        "eyes_image",
        "engineering_eyes",
        "workspace",
        "open_argoptes",
        "evidence",
        "vision",
        "multiview",
        "control",
        "detail_crop",
        "preview",
    }
    if need - names:
        raise ValueError("Missing MCP tools " + str(need - names))
    subprocess.run(cmd + ["--help"], capture_output=True, timeout=20, check=True)
    return dict(tools=sorted(names), cli="ok", server="fresh process")


def evidence(paths):
    def read(path):
        import cv2, numpy

        if Path(path).suffix.lower() in (".heic", ".heif"):
            from pillow_heif import open_heif
            from PIL import ImageOps
            im = ImageOps.exif_transpose(open_heif(str(path)).to_pillow()).convert("RGB")
            return cv2.cvtColor(numpy.asarray(im), cv2.COLOR_RGB2BGR)
        return cv2.imdecode(numpy.fromfile(path, numpy.uint8), 1)

    rows = []
    seen = set()

    def verify(p, h):
        if not h or digest(p) != h:
            raise ValueError("Source changed or no checksum: " + str(p))

    def visit(path):
        path = Path(path).resolve()
        if path in seen:
            return
        seen.add(path)
        d = json.loads(path.read_text("utf-8-sig"))
        if d.get("schema") == "argoptes.video/1":
            inventory = json.loads((path.parent / "manifest.json").read_text("utf8"))
            flags = set(d["warnings"])
            required = {"tracks.json", "Review.html", "survey.jpg", "evidence.json"}
            required.update(v["thumbnail"] for v in d.get("unresolved_views", []))
            for detail in d.get("details", []):
                required.update([detail["original"], detail["overlay"], detail["evidence"]])
                required.update(
                    sample["overlay"] for sample in detail.get("follow", {}).get("samples", [])
                )
            for name, h in d["metadata"]["sources"].items():
                verify(name, h)
            for product in d["products"]:
                required.add(product["digital_twin"])
                for appearance in product["appearances"]:
                    flags.update(appearance["warnings"])
                    required.update([appearance["geometry"],appearance["motion"]])
                    if appearance["clip"]:
                        required.add(appearance["clip"])
                    for view in appearance["views"]:
                        required.update([view["original"], view["overlay"]])
            if not required.issubset(inventory) or d.get("cad_write") is not False:
                raise ValueError("Incomplete or unexpected video evidence")
            for name, h in inventory.items():
                artifact = (path.parent / name).resolve()
                if not artifact.is_relative_to(path.parent):
                    raise ValueError("Invalid video artifact")
                verify(artifact, h)
            if not d.get("independent_physical_validation"):
                flags.add("NO_INDEPENDENT_PHYSICAL_VALIDATION")
            rows.append(dict(report=str(path), action="video_twin", flags=sorted(flags)))
            return
        r = d["result"]
        o = d["input"]
        a = r["action"]
        flags = list(r.get("warnings", [])) + list(r.get("issues", []))
        if r.get("status") in ("review", "rejected"):
            flags.append(r["status"])
        if r.get("rejected"):
            flags.append("Rejected tracks: " + str(r["rejected"]))
        if "review_sha256" in r:
            verify(path.parent / "Review.html",r["review_sha256"])
            flags.append("Read-only review: " + r["agent"]["reason"])
        for p, h in r.get("sha256", {}).items():
            verify(p, h)
        for s in r.get("sources", []):
            verify(s["path"], s["sha256_file"])
        for v, s in zip(o.get("views", []), r.get("sources", [])):
            if v.get("camera"):
                verify(v["camera"], s.get("lens_sha256"))
        for key in ("spatial_report", "plane_report"):
            if o.get(key):
                visit(o[key])
        if a == "survey":
            for v, s in zip(o["views"], r["views"], strict=True):
                if hashlib.sha256(read(v["path"])).hexdigest() != s["sha256"]:
                    raise ValueError("Survey frame changed: " + v["path"])
                if s.get("duplicate_of"):
                    flags.append("Duplicate view " + str(s["id"]))
            if r["missing"]:
                flags.append("Unseen " + str(r["missing"]))
        elif a == "audit":
            for p, h in zip(o["versions"], r["revisions"], strict=True):
                verify(p, h)
            flags.extend(r.get("review",{}).get("reasons",[]))
            if not any(v.get("holdout") for v in o["views"]):
                flags.append("No independent view")
            for view in r["rows"]:
                for rev in view["history"]:
                    if not Path(rev["map"]).is_file():
                        flags.append("Missing overlay")
                    if rev.get("regressed"):
                        flags.append(
                            "Regression view %s revision %s %s"
                            % (view["id"], rev["revision"], rev["regressed"])
                        )
        elif a in ("measure","fit2d"):
            expected = {"survey.jpg", "points.csv"} | {
                f"map{i+1}.png" for i in range(len(o["segments" if a=="measure" else "features"]))
            }
            if a=="fit2d": expected.add("residuals.csv")
            if set(r["output_sha256"]) != expected:
                raise ValueError("Incomplete measurement evidence")
            for name in expected:
                verify(path.parent / name, r["output_sha256"][name])
            flags.append(r["warning"])
        elif a in ("rangefit","selfcal","ruler"):
            names={f"map{i+1}.png" for i in range(len(o["views"]))}
            if a=="ruler" or (a=="rangefit" and all("tick_mm" in v for v in o["views"])):
                names.update(f"ticks{i+1}.csv" for i in range(len(o["views"])))
            if a=="rangefit":
                names.add("profile.csv")
            if set(r["output_sha256"]) != names:
                raise ValueError("Incomplete calibration evidence")
            for name,h in r["output_sha256"].items():
                verify(path.parent / name,h)
        elif a in ("rig","holes","stepcal","cadcheck","pattern"):
            required={"rig":{"rig.csv"},"holes":{"holes.csv","edges.csv"},"stepcal":{"levels.csv"},"cadcheck":{"comparison.csv"},"pattern":{"pattern.csv","correspondence.csv"}}[a]
            count=len(o["views"]) if a not in ("cadcheck","pattern") else 0
            if a in ("cadcheck","pattern"):
                for item in o["receipts"]:
                    verify(item["report"],item["sha256"])
                    visit(item["report"])
                    parent=json.loads(Path(item["report"]).read_text("utf8"))
                    count+=len(parent["input"]["views"])
            required.update(f"map{i+1}.png" for i in range(count))
            if count<1 or set(r["output_sha256"])!=required or not r.get("review_sha256"):
                raise ValueError("Missing mechanical evidence")
            for name,h in r["output_sha256"].items():
                verify(path.parent / name,h)
        elif a == "cylinder":
            if set(r["output_sha256"]) != {"map1.png", "cylinder.csv"}:
                raise ValueError("Incomplete cylinder evidence")
            for name,h in r["output_sha256"].items():
                verify(path.parent / name,h)
        elif a == "bundle":
            for i in range(len(o["views"])):
                if not (path.parent / f"map{i+1}.png").is_file():
                    raise ValueError("Missing bundle overlay")
        elif a == "inspect":
            for k, g in r["coverage"].items():
                if g["max_ray_angle_deg"] < 12:
                    flags.append(k + " — " + g["next_action"])
        elif a in ("dense", "cloud"):
            if a == "dense" or r.get("units") != "mm":
                flags.append("Confirm cloud segmentation and scale")
        elif a in ("candidates", "target"):
            flags.append("Preparation only; not a measurement")
        elif a in ("probe","network"):
            flags.append("Verify geometry and uncertainty assumptions")
        elif a == "axis":
            flags.append("Conditional scalar projection only")
        elif a == "solid":
            for v, row in zip(o["views"], r["views"], strict=True):
                verify(v["path"], r["sha256"].get(v["path"]))
                if not Path(row["map"]).is_file():
                    raise ValueError("Missing projection map")
        elif a == "meridian":
            for v, row in zip(o["views"], r["observations"], strict=True):
                verify(v["path"], r["sha256"].get(v["path"]))
                if v["id"] != row["id"]:
                    raise ValueError("Mismatched observation")
                flags.extend(row["flags"])
        elif a not in ("plane", "spatial", "gauge"):
            raise ValueError("Unsupported action " + str(a))
        rows.append(dict(report=str(path), action=a, flags=sorted(set(flags))))

    for p in paths:
        visit(p)
    return dict(
        reports=rows,
        scope="Checksums and reported flags only. No physical certification.",
    )


parser = argparse.ArgumentParser()
sub = parser.add_subparsers(dest="mode", required=True)
sub.add_parser("doctor")
ev = sub.add_parser("evidence")
ev.add_argument("reports", nargs="+")
ev.add_argument("--out")
args = parser.parse_args()
try:
    r = doctor() if args.mode == "doctor" else evidence(args.reports)
    code = int(any(x["flags"] for x in r.get("reports", [])))
    r["status"] = "review" if code else "checks_passed"
    if getattr(args, "out", None):
        with open(args.out, "x", encoding="utf8") as f:
            json.dump(r, f, ensure_ascii=False, indent=2)
    print(json.dumps(r))
except Exception as exc:
    print(json.dumps(dict(status="invalid", error=str(exc))))
    code = 2
sys.exit(code)
