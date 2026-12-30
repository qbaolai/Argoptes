"""Traceable two-point estimates on a single approximately front-facing plane."""

import csv
import hashlib
import math
import re

import cv2 as cv
import numpy as np

from eyes10 import check, read, save


def measure(o, out):
    check(len(o["views"]) == 1, "Use one view per scale")
    im = read(o["views"][0]["path"])
    h, w = im.shape[:2]
    ref = o["reference"]
    items = o["segments"]
    check(isinstance(items, list) and 1 <= len(items) <= 24, "Provide 1-24 segments")

    def number(n):
        check(
            type(n) in (int, float) and math.isfinite(n) and 0 < n <= 1e9,
            "Expected positive finite mm",
        )
        return n

    def segment(item):
        pts = np.asarray([item["a"], item["b"]])
        check(
            pts.shape == (2, 2)
            and pts.dtype.kind in "iuf"
            and np.all((pts >= 0) & (pts <= [w - 1, h - 1])),
            "Invalid image coordinates",
        )
        length = math.dist(*pts)
        check(length >= 1, "Segment shorter than one pixel")
        return pts, length

    base, pixels = segment(ref)
    mm = number(ref["mm"])
    scale = pixels / mm
    check(math.isfinite(scale), "Invalid scale")
    rows = []
    seen = set()
    for item in items:
        name = item["id"]
        check(
            re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,23}", name) and name not in seen,
            "Use unique short ASCII identifiers starting with a letter",
        )
        seen.add(name)
        pts, length = segment(item)
        value = length / scale
        cad = number(item["cad_mm"]) if "cad_mm" in item else None
        rows.append(
            dict(
                id=name,
                ax=pts[0, 0].item(),
                ay=pts[0, 1].item(),
                bx=pts[1, 0].item(),
                by=pts[1, 1].item(),
                ref_ax=ref["a"][0],
                ref_ay=ref["a"][1],
                ref_bx=ref["b"][0],
                ref_by=ref["b"][1],
                ref_mm=mm,
                px_per_mm=scale,
                pixels=length,
                estimate_mm=value,
                cad_mm=cad,
                delta_mm=value - cad if cad else None,
            )
        )
    ledger = out / "points.csv"
    with ledger.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    ratio = min(1440 / w, 1100 / h, 3)
    size = (max(1, round(w * ratio)), max(1, round(h * ratio)))
    photo = cv.resize(
        im, size, interpolation=cv.INTER_AREA if ratio < 1 else cv.INTER_LINEAR
    )
    x = (1440 - size[0]) // 2
    cyan, gold, white = (205, 226, 48), (51, 190, 255), (245, 242, 230)
    files = [ledger]
    for i, row in enumerate(rows, 1):
        page = np.full((size[1] + 226, 1440, 3), (46, 32, 19), np.uint8)
        page[78 : 78 + size[1], x : x + size[0]] = photo

        def label(text, y, color, font=0.85):
            cv.putText(
                page, text, (32, y), cv.FONT_HERSHEY_SIMPLEX, font, color, 2, cv.LINE_AA
            )

        label(
            f"ARGOPTES    /    {row['id']}    /    {row['estimate_mm']:.3f} mm   (estimate)",
            50,
            white,
            1,
        )
        for coords, color in [(base, gold), (segment(items[i - 1])[0], cyan)]:
            a, b = np.rint(
                (coords + 0.5) * (np.array(size) / [w, h]) - 0.5 + [x, 78]
            ).astype(int)
            for width, ink in [(8, (16, 20, 22)), (4, color)]:
                cv.line(page, a, b, ink, width, cv.LINE_AA)
            for p in [a, b]:
                cv.circle(page, p, 10, (15, 15, 15), -1)
                cv.circle(page, p, 7, color, -1)
        y = 78 + size[1]
        label(
            f"Reference    {pixels:.2f} px  /  {mm:g} mm    =    {scale:.4f} px/mm",
            y + 39,
            gold,
        )
        comparison = (
            ""
            if row["cad_mm"] is None
            else f"     CAD {row['cad_mm']:g} mm     delta {row['delta_mm']:+.3f} mm"
        )
        label(
            f"Segment     {row['pixels']:.2f} px    /    {scale:.4f} px/mm"
            + comparison,
            y + 83,
            cyan,
        )
        label(
            "Single scale  |  Perspective and depth offsets uncorrected  |  Display precision is not accuracy",
            y + 124,
            white,
            0.71,
        )
        files.append(out / f"map{i}.png")
        save(out, files[-1].name, page)
        if i == 1:
            save(out, "survey.jpg", page)
            files.append(out / "survey.jpg")
    return dict(
        rows=rows,
        sheet=str(out / "survey.jpg"),
        csv=str(ledger),
        maps=[str(out / f"map{i + 1}.png") for i in range(len(rows))],
        output_sha256={
            p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files
        },
        warning="Single-scale estimate only. Check coplanarity, perspective and scale independently.",
    )
