"""Build and reopen a complete local reverse-engineering package. Input: project directory and external JSON plan."""

from pathlib import Path
import sys, json, zipfile, shutil, hashlib, subprocess, html, re, tempfile, math
from urllib.parse import quote, unquote


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(p):
    return json.loads(p.read_text("utf-8-sig"))


def dump(p, v):
    p.write_text(json.dumps(v, ensure_ascii=False, indent=2), "utf8")


def rel(p):
    return p.relative_to(base).as_posix()


def copy(src, dst):
    if dst.exists():
        require(sha(src) == sha(dst), "Different file already exists " + str(dst))
    else:
        shutil.copy2(src, dst)


def link(p, label=None):
    return '<a href="' + quote(rel(p)) + '">' + html.escape(label or rel(p)) + "</a>"


def execute(sc, src, dst, edits, log):
    cmd = [sc, "run", str(src), "--json-out", str(log)]
    if dst:
        cmd += ["--save", str(dst)]
    for k, v in edits.items():
        cmd += ["--param", k + "=" + str(v)]
    subprocess.run(cmd, check=True, capture_output=True, timeout=240)
    r = read(log)
    require(
        r["body_count"] == plan["bodies"] and all(t["closed"] for t in r["bodies"]),
        "Invalid body count or open shell",
    )
    return [
        round(
            max(t["bbox"]["max"][i] for t in r["bodies"])
            - min(t["bbox"]["min"][i] for t in r["bodies"]),
            5,
        )
        for i in range(3)
    ]


def native():
    import os

    sc = os.getenv("SOLIDCRAFT_CLI") or shutil.which("solidcraft-cli")
    require(sc, "Set SOLIDCRAFT_CLI to a trusted executable")
    src = base / "CAD" / (plan["name"] + ".sc")
    with zipfile.ZipFile(src) as z:
        require(z.testzip() is None, "Damaged SC")
        doc = json.loads(z.read("document.json"))
    features = doc["features"]
    params = [x for x in doc["params"] if not x.get("model")]
    require(
        params
        and features
        and any(x["type"] not in ("import", "sketch") for x in features),
        "Need native driving features",
    )
    require(
        plan["edits"]
        and set(plan["edits"]) == set(plan["restore"])
        and set(plan["edits"]) <= {x["name"] for x in params},
        "Check parameter list",
    )
    dump(base / "CAD" / "Parameters.json", params)
    dump(base / "CAD" / "FeatureTree.json", features)
    a = read(qa / "Build.json")
    solves = [t for t in a if "dof" in t]
    require(
        len(solves) >= sum(t["type"] == "sketch" for t in features)
        and all(t["dof"] == 0 and not t.get("failing") for t in solves),
        "Missing or unconstrained sketch solve",
    )
    if plan["bodies"] > 1:
        t = a[-1]
        require(
            t["count"] == 0
            and not any(
                t.get(k)
                for k in (
                    "truncated",
                    "unchecked",
                    "budget_exceeded",
                    "pairs_not_checked",
                )
            ),
            "Interference or incomplete check",
        )
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp) / "change.sc"
        orig = execute(sc, src, None, {}, qa / "Nominal.json")
        alt = execute(sc, src, temp, plan["edits"], qa / "Changed.json")
        back = execute(sc, temp, None, plan["restore"], qa / "Restored.json")
    require(
        orig == back
        and alt != orig
        and all(
            math.dist(got, want) < 0.01
            for got, want in [(orig, plan["size"]), (alt, plan["changed_size"])]
        ),
        "Unexpected regeneration",
    )
    dump(
        qa / "Regeneration.json",
        dict(
            native_sha256=sha(src),
            parameters=len(params),
            features=len(features),
            sketch_dof=[t["dof"] for t in solves],
            original=orig,
            edits=plan["edits"],
            changed=alt,
            restore=plan["restore"],
            restored=back,
        ),
    )


def gather():
    paths = [Path(x) for x in plan["reports"]]
    require(paths and len(paths) == len(set(paths)), "Missing or duplicate reports")
    checks = subprocess.run(
        [
            sys.executable,
            str(Path(__file__).with_name("check.py")),
            "evidence",
            *map(str, paths),
        ],
        capture_output=True,
    )
    require(checks.returncode in [0, 1], checks.stdout.decode(errors="replace"))
    summary = json.loads(checks.stdout)
    dump(qa / "EvidenceCheck.json", summary)
    pages = []
    ids = set()
    actions = set()
    inputs = set()
    mappings = {}
    tracked = set()
    for i, p in enumerate(paths, 1):
        data = read(p)
        r = data["result"]
        act = r["action"]
        actions.add(act)
        require(
            p.name == "evidence.json" and p.parent.name not in ids, "Bad source report"
        )
        ids.add(p.parent.name)
        folder = base / "Argoptes" / ("%02d-" % i + act + "-" + p.parent.name[:8])
        folder.mkdir(exist_ok=True)
        for src in p.parent.rglob("*"):
            if src.is_file():
                f = folder / src.relative_to(p.parent)
                f.parent.mkdir(exist_ok=True, parents=True)
                copy(src, f)
                mappings[str(src)] = rel(f)
                if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".bmp"):
                    tracked.add(rel(f))
        required = []
        if act == "survey":
            required = ["survey.jpg"]
        if act in ("measure","fit2d","cylinder","rangefit","selfcal","ruler"):
            required = list(r["output_sha256"])
            dest = base / "Measurements" / folder.name
            dest.mkdir(parents=True, exist_ok=True)
            for name in required:
                copy(folder / name, dest / name)
        if act == "inspect":
            required = ["survey.jpg"] + ["map%d.png" % t["tile"] for t in r["tiles"]]
        if act == "audit":
            required = [Path(m["map"]).name for v in r["rows"] for m in v["history"]]
        require(
            all((folder / f).is_file() for f in required),
            "Missing engine image " + str(p),
        )
        for v in data["input"].get("views", []):
            src = Path(v["path"])
            if src not in inputs:
                inputs.add(src)
                dst = base / "Source" / src.name
                if dst.exists() and sha(dst) != sha(src):
                    dst = dst.with_name(sha(src)[:10] + "-" + src.name)
                copy(src, dst)
                mappings[str(src)] = rel(dst)
    require(
        set(plan.get("actions", ["survey", "inspect", "audit"])) <= actions,
        "Missing planned evidence stage",
    )
    require(len(inputs) >= plan["source_count"], "Missing input views")
    for f in sorted((base / "Argoptes").rglob("*")):
        if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".bmp"):
            pages.append(
                '<figure><a href="'
                + quote(rel(f))
                + '"><img loading="lazy" src="'
                + quote(rel(f))
                + '"></a><figcaption>'
                + html.escape(str(f.parent.name) + " / " + f.name)
                + "</figcaption></figure>"
            )
    require(tracked, "Empty photo review")
    dump(qa / "LocalPaths.json", mappings)
    return pages, tracked, summary


def pack():
    native()
    pages, tracked, summary = gather()
    for ext in ("step", "stl"):
        require(
            (base / "Exchange" / (plan["name"] + "." + ext)).stat().st_size > 100,
            "Missing export",
        )
    for ext in ("pdf", "png", "dxf"):
        require(
            (base / "Drawings" / ("ISO." + ext)).stat().st_size > 100, "Missing drawing"
        )
    import fitz

    with fitz.open(base / "Drawings/ISO.pdf") as pdf:
        require(
            len(pdf) > 0
            and len(pdf[0].get_text()) > 30
            and pdf[0].get_pixmap().width > 100,
            "Invalid PDF",
        )
    require((base / "Visual/Preview.png").is_file(), "Missing preview")
    files = sorted(
        f
        for f in base.rglob("*")
        if f.is_file()
        and f.name not in ("Result.html", "Manifest.json")
        and not f.name.endswith(".blend1")
    )
    body = (
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>'
        + html.escape(plan["title"])
        + "</title><style>body{margin:auto;max-width:1160px;font:16px/1.6 Segoe UI,Arial;padding:32px;color:#18334a}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:18px}figure{margin:0;background:#edf3f7;padding:12px}img{width:100%;height:310px;object-fit:contain}a{color:#006b72}li{overflow-wrap:anywhere}h2{margin-top:36px}</style><h1>"
        + html.escape(plan["title"])
        + "</h1><p>"
        + html.escape(plan["note"])
        + "</p><main>"
    )
    for f in ["Visual/Preview.png", "Drawings/ISO.png"]:
        body += '<a href="' + f + '"><img src="' + f + '"></a>'
    body += "</main><h2>CAD · ISO · Checks</h2>" + "<br>".join(
        link(base / f)
        for f in [
            "CAD/" + plan["name"] + ".sc",
            "CAD/Parameters.json",
            "CAD/FeatureTree.json",
            "QA/Regeneration.json",
            "Drawings/ISO.pdf",
            "Drawings/ISO.dxf",
            "QA/EvidenceCheck.json",
        ]
    )
    body += (
        "<h2>Argoptes · "
        + str(len(pages))
        + " images</h2><main>"
        + "".join(pages)
        + "</main><h2>All files</h2><ul>"
        + "".join("<li>" + link(p) + "</li>" for p in files)
        + "</ul></html>"
    )
    index = base / "Result.html"
    index.write_text(body, "utf8")
    files.append(index)
    manifest = base / "Manifest.json"
    hashes = {rel(p): sha(p) for p in files}
    dump(
        manifest,
        dict(
            files=hashes,
            evidence_images=sorted(tracked),
            evidence_status=summary["status"],
        ),
    )
    archive = base.with_suffix(".zip")
    with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED, compresslevel=5) as z:
        for p in files + [manifest]:
            z.write(p, rel(p))
    with zipfile.ZipFile(archive) as z:
        require(
            z.testzip() is None
            and all(
                hashlib.sha256(z.read(k)).hexdigest() == v for k, v in hashes.items()
            ),
            "Archive hash mismatch",
        )
        require(
            all(
                unquote(k) in hashes
                for k in re.findall(
                    r'(?:href|src)="([^"]+)"', z.read("Result.html").decode()
                )
            ),
            "Broken local links",
        )
        from PIL import Image
        import io

        for k in tracked:
            Image.open(io.BytesIO(z.read(k))).verify()
    print(
        json.dumps(
            dict(
                zip=str(archive),
                files=len(files) + 1,
                images=len(tracked),
                archive_check="passed",
                evidence=summary["status"],
            )
        )
    )


if __name__ == "__main__":
    base = Path(sys.argv[1]).resolve()
    plan = read(Path(sys.argv[2]))
    qa = base / "QA"
    require(re.fullmatch(r"[\w -]+", plan["name"]), "Use a simple part name")
    for folder in ["Source", "Argoptes", "QA"]:
        (base / folder).mkdir(exist_ok=True)
    require(not base.with_suffix(".zip").exists(), "Use a new revision directory")
    pack()
