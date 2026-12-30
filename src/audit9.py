from locations import ASSETS

"""Offline proof sheets. No model or network calls."""
from pathlib import Path
from html import escape
from concurrent.futures import ThreadPoolExecutor
import hashlib, json, zipfile, re, os, uuid
import cv2 as cv, numpy as np
from PIL import Image, ImageDraw, ImageFont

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


def isolate(v, key, groups):
    w, h = v["size"]
    r = max(w, h) / 170
    buttons = [
        '<button class="active" data-mode="all">All</button><button data-mode="raw">Original</button>'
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
        x, y, z, t = map(float, sum(f["points"], []))
        buttons.append(
            f'<button data-mode="{id}">{j} · {title} · {f["mm"]:.2f} mm</button>'
        )
        shapes.append(
            f'<g id="{id}" stroke="#ffdb55" stroke-width="{r / 3}" fill="none"><path d="M{x} {y} L{z} {t}" stroke="#06182d" stroke-width="{r / 2}"/><path d="M{x} {y} L{z} {t}"/><circle cx="{x}" cy="{y}" r="{r}"/><circle cx="{z}" cy="{t}" r="{r}"/></g>'
        )
    return (
        "<p>"
        + "".join(buttons)
        + f'</p><svg hidden viewBox="0 0 {w} {h}"><image width="{w}" height="{h}" href="../{v["file"]}"/>'
        + "".join(shapes)
        + "</svg>"
    )


def build(root, data, pack=False):
    b = json.loads(data)
    folder = root / "Review"
    folder.mkdir(exist_ok=True)
    page = [
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Argoptes</title><style>body{background:#10161d;color:#eef6ff;font:16px Segoe UI,sans-serif;max-width:1100px;margin:auto;padding:24px}a{color:#efbd60;margin-right:18px}img{display:block;width:100%;max-height:75vh;object-fit:contain;background:#202f42;margin:15px 0}section{border-top:1px solid #425978;margin-top:32px}</style><header style="color:#efbd60;font:bold 20px Georgia"><img style="width:38px;display:inline;vertical-align:middle;background:none" src="data:image/png;base64,'
        + __import__("base64").b64encode((ASSETS / "mark32.png").read_bytes()).decode()
        + '"> ARGOPTES &nbsp; / &nbsp; Evidence review</header><h1>'
        + escape(b["name"])
        + '</h1><p>R · Reference / Number · Measurement or edge / N · Note / ! · Warning</p><p>Image-based estimates. Check perspective and ruler plane before use. Click an image to enlarge.</p><a href="observations.json">Data and coordinates</a>'
    ]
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
            f'<section><h2>{j:02} · {title}</h2><a href="{dest.name}">Annotated</a><a href="../{src.name}">Original</a>{isolate(v, key, groups)}<a class="sheet" href="{dest.name}"><img loading="lazy" alt="{title}" src="{dest.name}"></a></section>'
        )
    page.append((ASSETS / "viewer.html").read_text("utf-8-sig"))
    index = folder / "index.html"
    meta = folder / "observations.json"
    write(meta, data.encode())
    write(index, ("".join(page) + "</html>").encode())
    write(cache, json.dumps(fresh).encode())
    result = dict(index=str(index), views=len(fresh))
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
