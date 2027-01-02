"""Auditable, read-only view comparison for two independently processed captures."""

import csv
import json
import os
import uuid
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

import video_frames as vf
from video_history import read, receipt
from video_source import media_file, write_json


def _token(value):
    if isinstance(value, dict):
        if not value.get("manifest_sha256"):
            raise ValueError("Missing comparison inventory hash")
        return {k: value[k] for k in ("report", "sha256", "manifest_sha256")}
    file = media_file(value)
    if file.name != "evidence.json":
        data = read(file)
        if not isinstance(data, dict):
            raise ValueError("Expected a capture receipt")
        return _token(data)
    # A Studio user may start from a selected capture directory. Pin both
    # files now, then verify all entries before loading any geometry.
    manifest = media_file(file.parent / "manifest.json")
    return {
        "report": str(file),
        "sha256": vf.sha(file),
        "manifest_sha256": vf.sha(manifest),
    }


def _local(root, path):
    p = media_file(root / path)
    if not p.is_relative_to(root):
        raise ValueError("Evidence does not belong to the selected capture")
    return p


def _extract(source, side, p, kind, load):
    root, report = source
    item = next(
        a
        for group in report["products"]
        if group["id"] == p["product"]
        for a in group["appearances"]
        if a["id"] == p["appearance"]
    )
    p["geometry"] = item["geometry"]
    p["review"] = "Review.html"
    if kind == "detail":
        detail = report["details"][p["detail_index"]]
        if (detail["frame"], detail["appearance"]) != (p["frame"], p["appearance"]):
            raise ValueError(f"{side} detail/appearance mismatch")
        p["detail_evidence"] = detail["evidence"]
        p["label"] = detail["label"]
        if len(detail["axes_deg"]) != 1:
            return {}
        return {"projected_angle": (detail["axes_deg"][0], "deg", "manual_roi")}
    geo = load(_local(root, item["geometry"]))
    return {
        r["feature"]: (r["value"], r["unit"], r["scope"])
        for r in geo["measurements"]
        if r["frame"] == p["frame"]
        and r["unit"] == "mm"
        and r["feature"]
        in (
            "length",
            "width",
            "ring_outer_major",
            "ring_outer_minor",
            "ring_inner_major",
            "ring_inner_minor",
        )
        and r.get("scope") in ("verified_plane", "board_projection")
    }


def compare(options, progress=None, cancel=None):
    from video_pairing import rank

    def checkpoint(fraction):
        if cancel is not None and cancel.is_set():
            raise InterruptedError
        if progress:
            progress(fraction, "Đối chiếu hai báo cáo")

    tokens = {}
    sources = []
    for n, k in enumerate(("left", "right")):
        checkpoint(0.12 * n)
        t = _token(options[k])
        tokens[k] = t
        sources.append(receipt(t))
    checkpoint(0.25)
    if sources[0][0] == sources[1][0]:
        raise ValueError("Select two distinct capture reports")
    controls = {
        k: options[k]
        for k in ("left_product", "right_product", "left_frame", "right_frame", "limit")
        if k in options
    }
    ranked = rank(*sources[0], *sources[1], controls)
    left_hashes, right_hashes = (
        set(r["metadata"]["sources"].values()) for _, r in sources
    )
    # Ranking is by view similarity. Adjacent frames and the same reference
    # photo may recur, and must never count as independent observations.
    seen = set()
    for pair in ranked["pairs"]:
        keys = {(k, pair[k]["frame"]) for k in ("left", "right")}
        if keys.intersection(seen):
            pair["flags"].append("REUSED_VIEW")
        seen.update(keys)
        if left_hashes.intersection(right_hashes):
            pair["flags"].append("SHARED_SOURCE")
    result = dict(
        ranked,
        action="twin_compare",
        schema="argoptes.comparison/1",
        inputs=tokens,
        options=controls,
        identity_confirmed=False,
        same_state_confirmed=False,
        independent_physical_validation=False,
        conditional_observations=[],
        cad_write=False,
    )
    checkpoint(0.7)
    base = Path(options.get("output", vf.ROOT)).resolve()
    if not base.is_relative_to(vf.ROOT.parent.resolve()):
        raise ValueError("Output outside media root")
    out = base / ("Compare-" + uuid.uuid4().hex)
    load = lru_cache(maxsize=12)(read)
    rows = []
    for ix, pair in enumerate(result["pairs"]):
        values = []
        for k, source in zip(("left", "right"), sources):
            side = pair[k]
            values.append(_extract(source, k, side, pair["kind"], load))
            side["links"] = {
                name: quote(
                    Path(os.path.relpath(_local(source[0], side[name]), out)).as_posix()
                )
                for name in (
                    "review",
                    "geometry",
                    "overlay",
                    "original",
                    "detail_evidence",
                )
                if side.get(name)
            }
        pair["differences"] = []
        a, b = values
        for key in a:
            if key not in b or a[key][1] != b[key][1]:
                continue
            difference = {
                "feature": key,
                "unit": a[key][1],
                "left": a[key][0],
                "right": b[key][0],
                "left_scope": a[key][2],
                "right_scope": b[key][2],
                "absolute_difference": abs(a[key][0] - b[key][0]),
                "conditional": False,
            }
            pair["differences"].append(difference)
            rows.append(
                [
                    ix + 1,
                    pair["left"]["frame"],
                    pair["right"]["frame"],
                    key,
                    a[key][1],
                    a[key][0],
                    b[key][0],
                    difference["absolute_difference"],
                    "diagnostic_only",
                ]
            )
    load.cache_clear()
    checkpoint(0.9)
    out.mkdir(parents=True)
    report = out / "comparison.json"
    write_json(report, result)
    with (out / "Comparison.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(
            [
                "pair",
                "left_frame",
                "right_frame",
                "feature",
                "unit",
                "left",
                "right",
                "absolute_difference",
                "scope",
            ]
        )
        writer.writerows(rows)
    page = out / "Compare.html"
    payload = json.dumps(result, allow_nan=False, ensure_ascii=False).replace(
        "<", r"\u003c"
    )
    page.write_text(PAGE.replace("@DATA@", payload), encoding="utf8")
    if progress:
        progress(1, "Hoàn tất")
    return dict(result, report=str(report), review=str(page), sha256=vf.sha(report))


PAGE = r"""<!DOCTYPE html>
<html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self' file:; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'">
<title>Argoptes · Đối chiếu góc nhìn</title>
<style>
*{box-sizing:border-box}body{background:#101719;color:#eef5f3;font:16px/1.55 system-ui,sans-serif;margin:0}
main{max-width:1280px;margin:auto;padding:30px 4% 46px}h1{font-size:clamp(27px,4vw,42px);letter-spacing:-.04em;line-height:1.15;margin:16px 0 8px}
a,header{color:#83e3d1;text-decoration:none}a:hover{text-decoration:underline}header{letter-spacing:.12em;font-weight:650}p,small{color:#b3c9c8}
nav{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin:18px 0}
button,select{padding:11px;border-radius:8px;color:inherit;background:#223333;border:1px solid #406361;font:inherit;cursor:pointer;max-width:100%}
select{flex:1;min-width:180px}button[aria-pressed=true]{background:#8ae4d1;color:#082a25}
aside{border-radius:9px;background:#332c1d;color:#ffe5a7;padding:14px}
section{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
article{background:#1e2a2c;border-radius:12px;overflow:hidden}article div{padding:12px 16px}article a{margin-right:14px}
img{display:block;width:100%;height:min(46vh,420px);object-fit:contain;background:#070a0c}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}th,td{padding:10px;border-bottom:1px solid #314246;text-align:right;white-space:nowrap}
td:first-child,th:first-child{text-align:left;padding-left:0}.scroll{overflow:auto}footer{font-size:14px;margin-top:20px;color:#abc2c4}
@media(max-width:760px){section{grid-template-columns:1fr}img{height:auto}th,td{padding:7px}nav{gap:7px}select{flex-basis:100%}}
</style><main><header>ARGOPTES &nbsp; / &nbsp; ĐỐI CHIẾU</header>
<h1>So hai góc nhìn</h1>
<p id="caption"></p>
<aside>Hãy kiểm tra đúng vật, cùng mặt và cùng trạng thái. Chênh lệch giữa hai lần quan sát chưa xác định sai số vật lý. Hai hình có thể cùng lệch nếu dùng chung một chuẩn sai.</aside>
<div id="content"><nav><select id="pairs" aria-label="Chọn cặp ảnh"></select><button id="marked" aria-pressed="true">Đường đo</button><button id="raw" aria-pressed="false">Ảnh gốc</button></nav>
<section id="photos"></section>
<p id="notes"></p>
<div class="scroll"><table><thead><tr><th>Đặc tính</th><th>Bên A</th><th>Bên B</th><th>Chênh lệch</th></tr></thead><tbody id="results"></tbody></table></div>
<p id="limits"></p></div>
<footer><a href="Comparison.csv">Tải bảng CSV</a> &nbsp; · &nbsp; <a href="comparison.json">Bằng chứng JSON</a> &nbsp; · &nbsp; Nhấn vào ảnh để xem đủ cỡ.</footer></main>
<script>
const data=@DATA@, el=id=>document.getElementById(id), picker=el('pairs');
const label={length:'Dài bao',width:'Rộng bao',ring_outer_major:'Vòng ngoài · trục lớn',ring_outer_minor:'Vòng ngoài · trục nhỏ',ring_inner_major:'Vòng trong · trục lớn',ring_inner_minor:'Vòng trong · trục nhỏ',projected_angle:'Góc chiếu trong vùng chọn'};
const reason={MANUAL_REGIONS:'Vùng do người dùng chọn',WEAK_OVERLAP:'Đường viền khác nhau',REFLECTION:'Cần đối chiếu mặt trước và sau',ORIENTATION_AMBIGUOUS:'Hướng vật chưa rõ',HAND_NEAR:'Tay gần vật',CLIPPED:'Vật chạm mép ảnh',RING_VISIBILITY_DIFFERS:'Mức thấy vòng khác nhau',IDENTITY_REVIEW:'Cần xác nhận cùng vật',NOT_IDENTITY:'Chưa xác định danh tính'};
Object.assign(reason,{NO_SILHOUETTE:'Thiếu đường viền vật',REUSED_VIEW:'Có ảnh đã dùng ở cặp trước',SHARED_SOURCE:'Hai báo cáo dùng chung tệp nguồn'});
let raw=false;
function make(tag,text){const n=document.createElement(tag);n.textContent=text;return n}
function show(){
 const v=data.pairs[Number(picker.value)];
 el('photos').replaceChildren();
 for(const [name,s] of [['A',v.left],['B',v.right]]){
  const card=document.createElement('article'), caption=make('div',name+' · '+s.product+' · '+s.appearance+' · #'+s.frame+(s.time_s==null?'':' · '+s.time_s.toFixed(3)+' s'));
  const link=document.createElement('a'), photo=new Image();
  link.href=photo.src=raw?s.links.original:s.links.overlay;link.target='_blank';photo.alt=s.label||('Góc nhìn '+name);link.append(photo);
  const refs=document.createElement('div');
  for(const [title,url] of [['Báo cáo gốc ↗',s.links.review],['Chi tiết ↗',s.links.detail_evidence||s.links.geometry]]){
   const r=make('a',title);r.href=url;r.target='_blank';refs.append(r)
  }
  card.append(caption,link,refs);el('photos').append(card)
 }
 el('results').replaceChildren();
 for(const d of v.differences){
  const tr=document.createElement('tr');tr.append(make('td',label[d.feature]||d.feature));
  for(const n of [d.left,d.right,d.absolute_difference])tr.append(make('td',n.toFixed(3)+(d.unit==='mm'?' mm':'°')));
  el('results').append(tr)
 }
 el('limits').textContent=!v.differences.length?'Không có đặc tính chung để đối chiếu ở cặp này.':v.kind==='detail'?'Góc nhọn trên ảnh. Chưa xác định góc quay 3D.':'So hình chiếu theo mặt chuẩn của mỗi lần đo. Độ cao, góc máy và vùng bị che có thể làm thay đổi kết quả.';
 const notes=v.flags.map(r=>reason[r]||r);
 if(!v.flags.includes('NO_SILHOUETTE'))notes.unshift('Mức trùng biên '+(100*v.iou).toFixed(1)+'%');
 el('notes').textContent=notes.join(' · ');
 el('raw').setAttribute('aria-pressed',String(raw));el('marked').setAttribute('aria-pressed',String(!raw));
}
for(const [i,v] of data.pairs.entries())picker.add(new Option((v.kind==='detail'?'Vùng chọn':'Biên dạng')+' · #'+v.left.frame+' ↔ #'+v.right.frame,i));
picker.onchange=show;el('raw').onclick=()=>{raw=true;show()};el('marked').onclick=()=>{raw=false;show()};
if(picker.length){el('caption').textContent='Đã xét '+data.compared+' cặp biên dạng. Xếp hạng theo hình dạng nhìn thấy, không dùng chênh lệch số đo để tìm cặp.';show()}
else{el('content').hidden=true;el('caption').textContent='Thiếu góc nhìn có thể so sánh. Hãy chụp lại cùng mặt của vật và để lộ hai đầu.'}
</script></html>"""
