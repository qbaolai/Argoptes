"""Preview or install the portable Codex integration. Never grant tool approvals."""

import argparse, json, os, shutil, subprocess, sys, tomllib, uuid
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--install", action="store_true")
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
exe = root / "Argoptes.exe"
if not exe.exists():
    exe = root / "dist/Argoptes/Argoptes.exe"
if not exe.exists():
    sys.exit("Extract the Windows distribution or build the executable first.")
skill = root / "workflow/argoptes"
target = Path.home() / ".agents/skills/argoptes"
cfg = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"
block = (
    "\n[mcp_servers.argoptes]\ncommand = "
    + json.dumps(str(exe), ensure_ascii=False)
    + '\nargs = ["--mcp"]\n'
)
print(cfg, block, "Copy skill to", target)
if not args.install:
    sys.exit(0)
old = cfg.read_bytes() if cfg.exists() else b""
settings = tomllib.loads(old.decode("utf-8-sig"))
if target.exists() or "argoptes" in settings.get("mcp_servers", {}):
    sys.exit("Existing Argoptes integration. Review manually. No changes made.")
if (
    "reality2cad" in settings.get("mcp_servers", {})
    or (target.parent / "reality2cad").exists()
):
    sys.exit(
        "Legacy integration detected. Follow the migration section in docs/GUIDE.md to avoid duplicate tools."
    )
data = old + block.encode()
tomllib.loads(data.decode("utf-8-sig"))
subprocess.run(
    [sys.executable, skill / "scripts/check.py", "doctor"],
    env={**os.environ, "ARGOPTES_EXE": str(exe)},
    check=True,
)
cfg.parent.mkdir(parents=True, exist_ok=True)
tmp = cfg.with_name("argoptes-" + uuid.uuid4().hex + ".tmp")
tmp.write_bytes(data)
if cfg.exists():
    backup = tmp.with_suffix(".bak")
    shutil.copy2(cfg, backup)
    print("Config backup", backup)
if (cfg.read_bytes() if cfg.exists() else b"") != old:
    sys.exit("Config changed. Retry setup.")
shutil.copytree(skill, target, ignore=shutil.ignore_patterns("__pycache__"))
(target / "install.json").write_text(json.dumps({"executable": str(exe)}), "utf8")
tmp.replace(cfg)
print("Restart Codex and verify the argoptes server.")
