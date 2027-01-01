"""Offline proof sheets. No model or network calls."""

import base64
import hashlib
import json
import re
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from html import escape
from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from locations import ASSETS

worker = ThreadPoolExecutor(1)
pending = {}


def write(p, data):
    tmp = p.with_name(uuid.uuid4().hex + ".tmp")
    try:
        tmp.write_bytes(data)
        tmp.replace(p)
    finally:
        tmp.unlink(missing_ok=True)


def render(src, v, groups):
    im = cv.imdecode(np.fromfile(src, np.uint8), 1)
    if im is None or hashlib.sha256(im).hexdigest() + ".png" != src.name:
        raise ValueError("Original image changed")
    pic = Image.fromarray(cv.cvtColor(im, cv.COLOR_BGR2RGB))
    w, h = pic.size
    s = max(13, round(max(w, h) / 95))
    th = max(2, s // 8)
    font = ImageFont.truetype("segoeuib.ttf", s)
    d = ImageDraw.Draw(pic)
    legend = []
    occupied = []

    def trace(points, color, tag, desc, close=False):
        pts = [tuple(map(round, p)) for p in points]
        if not pts:
            return
        line = pts + pts[:1] if close else pts
        if len(line) > 1:
            for ink, t in [("#101e32", th + 2), (color, th)]:
                d.line(line, ink, t)
        for x, y in pts if len(pts) <= 8 else pts[:1]:
            d.ellipse(
                (x - th * 2, y - th * 2, x + th * 2, y + th * 2), color, "#102234", 2
            )
        x, y = pts[len(pts) // 2] if len(pts) > 2 else np.mean(pts, axis=0)
        r = int(max(s, font.getlength(tag) / 2 + 6))
        X = max(r, min(w - r, x))
        for j in range(1, 100):
            Y = max(s, min(h - s, y + (-1) ** j * ((j + 1) // 2) * 2.1 * s))
            if all(abs(X - u) > r + q or abs(Y - vv) > 2 * s for u, vv, q in occupied):
                break
        occupied.append((X, Y, r))
        if j > 1:
            d.line((x, y, X, Y), color, th)
        d.rounded_rectangle((X - r, Y - s, X + r, Y + s), s // 3, "#102234", color, 2)
        d.text((X, Y), tag, font=font, fill=color, anchor="mm")
        legend.append((color, tag + "   " + desc))

    ref = v["ref"]
    if ref:
        trace(
            ref.get("marks") or ref["points"],
            "#53f8bd",
            "R",
            f"{ref['method']}   {ref.get('interval_mm', ref['mm']):g} mm"
            + (
                " / interval"
                if ref["method"] == "multi"
                else f" × {ref['height_mm']} mm"
                if ref["method"] == "plane"
                else ""
            ),
            ref["method"] == "plane",
        )
    for j, f in enumerate(v["rows"] + v["features"], 1):
        pts = f.get("poly_px") or f.get("segment_px") or f.get("points") or f.get("roi")
        if "axes_px" in f:
            pts = cv.ellipse2Poly(
                tuple(np.rint(f["center_px"]).astype(int).tolist()),
                tuple(np.rint(np.array(f["axes_px"]) / 2).astype(int).tolist()),
                round(f["angle_deg"]),
                0,
                360,
                3,
            )
        name = " / ".join(
            filter(
                None,
                [f.get("label") or f.get("kind")]
                + [g["name"] for g in groups if f["id"] in g["ids"]],
            )
        )
        warn = ", ".join(f.get("warnings", []))
        trace(
            pts,
            "#ffbb55" if warn else "#60dbff",
            str(j),
            name
            + (f"   {f['mm']:.2f} mm" if "mm" in f else "")
            + ("   ! " + warn if warn else ""),
        )
    for j, n in enumerate(v.get("pins", []), 1):
        trace([n["point"]], "#ffe565", "N" + str(j), n["text"])
    lines = []
    for color, t in legend:
        part = ""
        for ch in t.replace("\n", " "):
            part += ch
            if len(part) >= max(8, int(w / s * 0.88)):
                lines.append((color, part))
                part = ""
        if part:
            lines.append((color, part))
    if lines:
        out = Image.new("RGB", (w, h + int(s * (1.6 * len(lines) + 1))), "#102234")
        out.paste(pic)
        pen = ImageDraw.Draw(out)
        for j, (color, t) in enumerate(lines):
            pen.text((s, h + s * (0.35 + j * 1.6)), t, color, font)
        pic = out
    return cv.imencode(
        ".png",
        cv.cvtColor(np.asarray(pic), cv.COLOR_RGB2BGR),
        [cv.IMWRITE_PNG_COMPRESSION, 1],
    )[1].tobytes()


def _caption(en, vi):
    return f'<span lang="en">{escape(en)}</span><span lang="vi">{escape(vi)}</span>'


_STUDIO = """
<style>
*{box-sizing:border-box}
body{max-width:1100px;margin:auto;padding:clamp(12px,3vw,32px);background:#f3f7fa;color:#132537;font:16px/1.55 "Segoe UI",sans-serif;overflow-wrap:anywhere}
html[lang=en] span[lang=vi],html[lang=vi] span[lang=en]{display:none}
header,.legend,.tools,.links{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
header{justify-content:space-between;border-bottom:1px solid #cedae1;padding-bottom:14px}
.brand{font-weight:700;letter-spacing:.08em}
.brand img{vertical-align:middle;margin-right:8px}
h1{font-size:clamp(24px,4vw,34px);margin:16px 0 4px}
h2{font-size:1.15rem;margin:0}
p{margin:8px 0}
a{color:#006e63;font-weight:600;text-underline-offset:3px}
.card,section{background:#fff;border:1px solid #d7e2e9;border-radius:12px;margin-top:16px;padding:clamp(12px,2vw,20px)}
.card{border-left:5px solid #006e63}
.legend{background:#132537;color:#fff;padding:10px 16px;border-radius:9px;margin:12px 0;gap:6px 22px;font-size:.94rem}
.legend b{margin-right:5px}
.hint{background:#fff3db;color:#744009;border-left:4px solid #c47a08;padding:8px 12px;margin:12px 0}
section button,.switch label{display:inline-block;font:inherit;font-size:.94rem;padding:7px 12px;border:1px solid #b9cbd4;color:#132537;border-radius:8px;background:#fff;cursor:pointer;margin:0;max-width:100%;overflow-wrap:anywhere}
section button.active,.switch input:checked+label{background:#006e63;border-color:#006e63;color:#fff}
.switch input{position:absolute;opacity:0;width:1px;height:1px}
.switch input:focus-visible+label,:focus-visible{outline:3px solid #1e73bd;outline-offset:3px}
section button:hover,.switch label:hover{border-color:#006e63}
.tools{margin:14px 0;gap:8px}
.links{font-size:.92rem;gap:6px 18px}
.sheet img,section svg{display:block;width:100%;max-height:75vh;object-fit:contain;background:#edf2f6;border-radius:8px}
details{margin-top:10px}
summary{cursor:pointer;font-weight:600;color:#006e63}
li{white-space:pre-wrap}
@media print{.tools,.switch,.links{display:none}section{break-inside:avoid}}
</style>
<script>
const languages=document.querySelectorAll('input[name=language]');
function setLanguage(code){
 document.documentElement.lang=code;
 languages.forEach(input=>input.checked=input.value===code);
}
languages.forEach(input=>input.addEventListener('change',()=>setLanguage(input.value)));
setLanguage(navigator.language.toLowerCase().startsWith('vi')?'vi':'en');
document.querySelector('.switch').hidden=false;
document.addEventListener('click',ev=>{
 const selected=ev.target.closest('button[data-mode]');
 if(selected)selected.closest('section').querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',b===selected));
});
</script>
"""


def _header(name):
    logo = base64.b64encode((ASSETS / "mark32.png").read_bytes()).decode()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Argoptes · {
        escape(name)
    }</title></head>
<body id="top"><header><div class="brand"><img src="data:image/png;base64,{
        logo
    }" width="32" height="32" alt="">ARGOPTES</div>
<div class="switch" hidden><input id="vi" type="radio" name="language" value="vi"><label for="vi" lang="vi">Tiếng Việt</label>
<input id="en" type="radio" name="language" value="en" checked><label for="en" lang="en">English</label></div></header>
<h1>{escape(name)}</h1><div class="card"><h2>{
        _caption("Review your measurements", "Kiểm tra số đo")
    }</h2>
<p>{
        _caption(
            "Switch between the original and the marked image. Select a numbered measurement to isolate its endpoints in yellow.",
            "Chuyển giữa ảnh gốc và ảnh có đánh dấu. Chọn từng số đo để xem riêng hai đầu đoạn đo màu vàng.",
        )
    }</p>
<div class="legend"><div><b style="color:#53f8bd">R</b> {
        _caption("Scale reference", "Mốc hiệu chuẩn")
    }</div>
<div><b style="color:#60dbff">1, 2…</b> {
        _caption("Measurement or edge", "Số đo hoặc cạnh")
    }</div>
<div><b style="color:#ffe565">N</b> {_caption("Note", "Ghi chú")}</div>
<div><b style="color:#ffbb55">!</b> {_caption("Warning", "Cảnh báo")}</div></div>
<p>{
        _caption(
            "These are image-based estimates. Check perspective and the ruler plane. Verify critical dimensions independently.",
            "Đây là số đo ước tính từ ảnh. Kiểm tra phối cảnh và mặt phẳng đặt thước. Đo lại các kích thước quan trọng bằng dụng cụ độc lập.",
        )
    }</p>
<a href="observations.json">{
        _caption("Data and coordinates", "Dữ liệu và tọa độ")
    } · JSON</a></div>"""


def _annotations(v):
    status = ""
    if not v["ref"]:
        status = (
            '<p class="hint">'
            + _caption(
                "No scale reference in this view. Set a known length before using millimetres.",
                "Ảnh này chưa có mốc hiệu chuẩn. Đặt một đoạn chuẩn đã biết trước khi dùng số đo theo mm.",
            )
            + "</p>"
        )
    warnings = [
        (i, f["warnings"])
        for i, f in enumerate(v["rows"] + v["features"], 1)
        if f.get("warnings")
    ]
    if warnings:
        lines = "".join(
            f"<li>! {i} · {escape(', '.join(items))}</li>" for i, items in warnings
        )
        status += (
            '<div class="hint"><strong>'
            + _caption(
                "Recheck the highlighted items", "Kiểm tra lại các mục được đánh dấu"
            )
            + f"</strong><ul>{lines}</ul></div>"
        )
    pins = v.get("pins", [])
    if pins:
        notes = "".join(
            f"<li>N{i} · {escape(pin['text'])}</li>" for i, pin in enumerate(pins, 1)
        )
        status += (
            "<details><summary>"
            + _caption("Notes", "Ghi chú")
            + f" ({len(pins)})</summary><ul>{notes}</ul></details>"
        )
    return status


def isolate(v, key, groups):
    w, h = v["size"]
    r = max(w, h) / 170
    buttons = [
        f'<button class="active" data-mode="all" aria-pressed="true">{_caption("All overlays", "Tất cả dấu đo")}</button><button data-mode="raw" aria-pressed="false">{_caption("Original", "Ảnh gốc")}</button>'
    ]
    shapes = []
    for j, f in enumerate(v["rows"], 1):
        id = f"{key}-{j}"
        title = escape(
            " / ".join(
                filter(
                    None,
                    [f.get("label")]
                    + [g["name"] for g in groups if f["id"] in g["ids"]],
                )
            )
        )
        x, y, z, t = (float(x) for point in f["points"] for x in point)
        buttons.append(
            f'<button data-mode="{id}" aria-pressed="false">{j} · {title} · {f["mm"]:.2f} mm</button>'
        )
        shapes.append(
            f'<g id="{id}" stroke="#ffdb55" stroke-width="{r / 3}" fill="none"><path d="M{x} {y} L{z} {t}" stroke="#06182d" stroke-width="{r / 2}"/><path d="M{x} {y} L{z} {t}"/><circle cx="{x}" cy="{y}" r="{r}"/><circle cx="{z}" cy="{t}" r="{r}"/></g>'
        )
    return (
        '<div class="tools">'
        + "".join(buttons)
        + f'</div><svg hidden viewBox="0 0 {w} {h}"><image width="{w}" height="{h}" href="../{v["file"]}"/>'
        + "".join(shapes)
        + "</svg>"
    )


def build(root, data, pack=False):
    b = json.loads(data)
    folder = root / "Review"
    folder.mkdir(exist_ok=True)
    page = [_header(b["name"])]
    if not b["views"]:
        page.append(
            "<p>"
            + _caption(
                "Add an image in Studio to begin.", "Thêm ảnh trong Studio để bắt đầu."
            )
            + "</p>"
        )
    files = set()
    cache = folder / "cache.json"
    try:
        old = json.loads(cache.read_text())
    except (OSError, ValueError):
        old = {}
    fresh = {}
    for j, (key, v) in enumerate(b["views"].items(), 1):
        if not re.fullmatch("I[0-9a-f]{10}", key) or not re.fullmatch(
            "[0-9a-f]{64}[.]png", v["file"]
        ):
            raise ValueError("Invalid image ID")
        src = root / v["file"]
        ids = {f["id"] for f in v["features"] + v["rows"]}
        groups = [g for g in b["groups"].values() if ids.intersection(g["ids"])]
        dest = folder / f"{j:02}-{key}.png"
        digest = hashlib.sha256(json.dumps([1, v, groups]).encode()).hexdigest()
        if old.get(key) != digest or not dest.exists():
            write(dest, render(src, v, groups))
        fresh[key] = digest
        files.update([src, dest])
        title = escape(Path(v["source"]).name)
        page.append(
            f"""<section><h2>{j:02} · {title}</h2>
{_annotations(v)}{isolate(v, key, groups)}
<a class="sheet" href="{dest.name}"><img loading="lazy" alt="{title}" src="{dest.name}"></a>
<div class="links"><a href="{dest.name}">{_caption("Open full overlay", "Mở ảnh đo đầy đủ")}</a>
<a href="../{src.name}">{_caption("Open original", "Mở ảnh gốc")}</a>
<a href="#top">↑ {_caption("Overview", "Tổng quan")}</a></div></section>"""
        )
    page.append((ASSETS / "viewer.html").read_text("utf-8-sig"))
    page.append(_STUDIO + "</body>")
    index = folder / "index.html"
    meta = folder / "observations.json"
    write(meta, data.encode())
    write(index, ("".join(page) + "</html>").encode())
    write(cache, json.dumps(fresh).encode())
    result = {"index": str(index), "views": len(fresh)}
    if pack:
        target = root / "Review.zip"
        tmp = target.with_suffix(".part")
        with zipfile.ZipFile(tmp, "w") as z:
            for p in files | {index, meta}:
                z.write(p, p.relative_to(root))
        tmp.replace(target)
        result["zip"] = str(target)
    return result


def schedule(root, data, wait=False, pack=False):
    prev = pending.get(root)
    if prev:
        prev.cancel()
    job = pending[root] = worker.submit(build, root, data, pack)
    return job.result() if wait else job
