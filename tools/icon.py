from pathlib import Path
from PIL import Image
import resvg_py

p = Path("assets/argoptes.png")
p.write_bytes(resvg_py.svg_to_bytes(svg_string=p.with_suffix(".svg").read_text()))
im = Image.open(p)
im.save(
    p.with_suffix(".ico"),
    sizes=[(s, s) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)],
)
for s in (32, 96):
    im.resize((s, s), Image.Resampling.LANCZOS).save(p.with_name(f"mark{s}.png"))
