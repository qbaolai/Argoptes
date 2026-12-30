"""Independent ZIP QA. Pass archive and the external plan to compare original analysis files."""

import sys, json, zipfile, io, hashlib, re
from pathlib import Path
from urllib.parse import unquote


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def verify(z, plan):
    h = lambda data: hashlib.sha256(data).hexdigest()
    names = set(z.namelist())
    need(
        len(names) == len(z.namelist()) and z.testzip() is None,
        "Archive damaged or duplicate paths",
    )
    sc = "CAD/" + plan["name"] + ".sc"
    for k in [
        sc,
        "Drawings/ISO.pdf",
        "Drawings/ISO.dxf",
        "Drawings/ISO.png",
        "CAD/Parameters.json",
        "CAD/FeatureTree.json",
        "QA/Regeneration.json",
        "QA/EvidenceCheck.json",
        "Result.html",
        "Visual/Preview.png",
        "Exchange/" + plan["name"] + ".step",
        "Exchange/" + plan["name"] + ".stl",
    ]:
        need(k in names and z.getinfo(k).file_size > 0, "Missing " + k)
    for i, p in enumerate(plan["reports"], 1):
        path = Path(p)
        act = json.loads(path.read_text("utf-8-sig"))["result"]["action"]
        prefix = "Argoptes/%02d-%s-%s/" % (i, act, path.parent.name[:8])
        for f in path.parent.rglob("*"):
            if f.is_file():
                item = prefix + f.relative_to(path.parent).as_posix()
                need(
                    item in names and h(f.read_bytes()) == h(z.read(item)),
                    "Missing or changed " + item,
                )
    manifest = json.loads(z.read("Manifest.json"))
    need(set(manifest["files"]) == names - {"Manifest.json"}, "File list differs")
    for k, v in manifest["files"].items():
        need(h(z.read(k)) == v, "Mismatch " + k)
    html = z.read("Result.html").decode()
    refs = {unquote(a) for a in re.findall(r'(?:src|href)="([^"]+)"', html)}
    need(
        refs <= names and set(manifest["evidence_images"]) <= refs,
        "Broken link or unlisted image",
    )
    doc = json.loads(zipfile.ZipFile(io.BytesIO(z.read(sc))).read("document.json"))
    need(
        doc["features"] == json.loads(z.read("CAD/FeatureTree.json")),
        "Wrong feature tree",
    )
    reg = json.loads(z.read("QA/Regeneration.json"))
    need(
        reg["native_sha256"] == h(z.read(sc))
        and reg["original"] == reg["restored"] != reg["changed"],
        "Wrong native model or missing rebuild",
    )
    return dict(
        files=len(names),
        images=len(manifest["evidence_images"]),
        links=len(refs),
        features=len(doc["features"]),
        status="archive_verified",
        evidence=manifest["evidence_status"],
    )


if __name__ == "__main__":
    with zipfile.ZipFile(sys.argv[1]) as z:
        print(
            json.dumps(verify(z, json.loads(Path(sys.argv[2]).read_text("utf-8-sig"))))
        )
