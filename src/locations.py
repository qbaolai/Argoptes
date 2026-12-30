import os, sys
from pathlib import Path

ASSETS = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / "assets"
DATA = Path(
    os.environ.get("ARGOPTES_DATA")
    or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Argoptes"
).resolve()
DATA.mkdir(exist_ok=True, parents=True)
