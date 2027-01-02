"""Assemble the Windows distribution from a clean PyInstaller build."""

from pathlib import Path
import sys, shutil, json, hashlib, importlib.metadata as meta, zipfile

base = Path(__file__).resolve().parents[1]
app = base / "dist/Argoptes"
assert (app / "Argoptes.exe").is_file()
for name in [
    "LICENSE",
    "docs/VI.md",
    "docs/VIDEO.md",
    "docs/VIDEO_MOTION.md",
    "docs/VIDEO_METRIC.md",
    "docs/VIDEO_RINGS.md",
    "docs/rc19/bottle-2.jpg",
    "docs/rc19/bottle-3.jpg",
    "docs/rc19/jaws-board.jpg",
    "docs/rc19/jaws-rail.jpg",
    "docs/rc19/measurements.csv",
    "docs/rc19/ruler-2.jpg",
    "docs/rc19/ruler-3.jpg",
    "docs/ruler-p2.jpg", "docs/ruler-comparison.csv",
    "docs/cp5000/Editor.png",
    "docs/cp5000/guide.jpg",
    "docs/cp5000/holster.jpg",
    "docs/cp5000/ledger.csv",
    "docs/cp5000/pencil.jpg",
    "docs/cp5000/Preview.png",

    "docs/jaw.png", "docs/jaw.csv", "docs/roller.png",
    "docs/bottle.jpg", "docs/bottle.csv",
    "docs/plate.png",
    "docs/edge.png",
    "docs/G01.md",
    "docs/G01.csv",
    "CHANGELOG.md",
    "SECURITY.md",
    "README.md",
    "AGENTS.md",
    "assets/argoptes.png",
    "docs/GUIDE.md",
    "docs/SCALE.md", "docs/HOLES.md", "docs/RIG.md", "docs/RC19.md", "docs/LAYOUT.md",
    "docs/ring/example.json",
    "docs/ring/target-2-0.png", "docs/ring/target-2-1.png", "docs/ring/target-2-2.png",
    "docs/SOLIDS.md",
    "docs/MERIDIAN.md",
    "workflow/argoptes/SOLIDS.md",
    "workflow/argoptes/MERIDIAN.md",
    "docs/RELEASE.md",
    "docs/workflow/pitch-circle.png",
    "docs/workflow/video-review.png",
    "docs/studio.png",
    "docs/studio-start.png",
    "tools/setup_agent.py",
    "workflow/argoptes/requirements.txt",
    "workflow/argoptes/SKILL.md",
    "workflow/argoptes/DELIVERY.md",
    "workflow/argoptes/SOLIDCRAFT.md",
    "workflow/argoptes/scripts/dimensions.py",
    "workflow/argoptes/scripts/dimensions.html",
    "workflow/argoptes/scripts/check.py",
    "workflow/argoptes/scripts/deliver.py",
    "workflow/argoptes/scripts/verify_zip.py",
]:
    (app / name).parent.mkdir(exist_ok=True, parents=True)
    shutil.copy2(base / name, app / name)
notes = app / "notices"
notes.mkdir(exist_ok=True)
inventory = {}
for d in meta.distributions():
    name = d.metadata["Name"]
    inventory[name] = d.version
    for f in d.files or []:
        if not any(
            f.name.lower().startswith(k) for k in ["license", "notice", "copying"]
        ):
            continue
        if ".." in f.parts or f.is_absolute():
            continue
        dest = notes / name / f
        dest.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(d.locate_file(f), dest)
shutil.copyfile(Path(sys.base_prefix) / "LICENSE.txt", notes / "Python.txt")
(notes / "build-environment.json").write_text(
    json.dumps(inventory, indent=2, sort_keys=True)
)
out = base / "release"
out.mkdir(exist_ok=True)
archive = out / "Argoptes-1.0.0-rc.19-win-x64.zip"
with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as z:
    for f in sorted(app.rglob("*")):
        if not f.is_file():
            continue
        assert not set(f.parts) & {
            "__pycache__",
            "Projects",
            ".session",
            "install.json",
            ".env",
        }
        z.write(f, f.relative_to(app.parent))
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
with archive.open("rb") as stream:
    digest = hashlib.file_digest(stream, "sha256").hexdigest()
archive.with_suffix(".zip.sha256").write_text(digest + "  " + archive.name + "\n")
print(archive, archive.stat().st_size, digest)
