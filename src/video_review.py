"""Offline review with explicit measurement and identity provenance."""

import json

import cv2 as cv
import numpy as np

from video_frames import sha
from video_source import read, save, small


def overlay(sample, measures, path):
    raw = sample["image"]
    image = raw.copy()
    h, w = image.shape[:2]
    d = max(1, round(max(h, w) / 1250))
    t = max(0.5, d * 0.43)
    cal = sample.get("calibration")
    if cal:
        for field, color in [("used_px", (214, 153, 32)), ("check_px", (48, 160, 249))]:
            for x, y in cal[field]:
                cv.circle(image, (round(x), round(y)), 4 * d, color, d, cv.LINE_AA)
    for pt in (sample.get("auto_ruler") or {}).get("ticks_px", []):
        cv.circle(image, tuple(np.rint(pt).astype("int32")), 3 * d, (70, 190, 255), d)
    poly = np.rint(sample["polygon"]).astype("int32")
    cv.polylines(image, [poly], True, (152, 220, 84), d, cv.LINE_AA)
    for axis in sample.get("axes", {}).get("segments", []):
        a, b = np.rint([axis["a"], axis["b"]]).astype("int32")
        cv.line(image, a, b, (229, 124, 228), d, cv.LINE_AA)
    for i, m in enumerate(measures):
        if m.get("ellipse_px"):
            cv.polylines(
                image,
                [np.rint(m["ellipse_px"]).astype("int32")],
                True,
                (255, 218, 76),
                d,
                cv.LINE_AA,
            )
        a, b = np.rint(m["endpoints"]).astype("int32")
        color = (240, 166, 88) if m["unit"] == "px" else (88, 207, 255)
        cv.line(image, a, b, color, d + 1, cv.LINE_AA)
        for p in [a, b]:
            cv.circle(image, p, 4 * d, color, -1, cv.LINE_AA)
        label = f"{m['feature']} {m['value']:.2f} {m['unit']}   {m['scope']}"
        at = (9 * d, round(32 * t * (i + 1)))
        cv.putText(image, label, at, 0, t, (21, 23, 22), 4 * d, cv.LINE_AA)
        cv.putText(image, label, at, 0, t, color, d, cv.LINE_AA)
    label = f"#{sample['frame']}    CHECK EDGES / PLANE / ID"
    if sample.get("identity_review"):
        label += "   ID REVIEW"
    if sample.get("native_refined") is False:
        label += "   APPROX. OUTLINE"
    cv.putText(image, label, (10 * d, h - 10 * d), 0, t, (0, 0, 0), 3 * d, cv.LINE_AA)
    cv.putText(image, label, (10 * d, h - 10 * d), 0, t, (255, 255, 255), d, cv.LINE_AA)
    save(path, image)


def sheet(out, items):
    tiles = []
    for view in items:
        image = small(read(out / view["overlay"]), 360)
        tile = np.full((274, 366, 3), 30, "uint8")
        image = small(image, min(360, int(246 * max(image.shape[:2]) / image.shape[0])))
        h, w = image.shape[:2]
        tile[:h, :w] = image
        cv.putText(
            tile,
            "#" + str(view["frame"]),
            (8, 266),
            0,
            0.52,
            (220, 230, 224),
            1,
            cv.LINE_AA,
        )
        tiles.append(tile)
    if not tiles:
        tile = np.full((274, 366, 3), 30, "uint8")
        cv.putText(
            tile, "No supported foreground", (14, 128), 0, 0.66, (255, 255, 255), 1
        )
        tiles = [tile]
    while len(tiles) % 3:
        tiles.append(np.zeros_like(tiles[0]))
    save(
        out / "survey.jpg",
        np.vstack([np.hstack(tiles[i : i + 3]) for i in range(0, len(tiles), 3)]),
    )


def review(out, r):
    views = [v for p in r["products"] for a in p["appearances"] for v in a["views"]]
    sheet(out, views[:60])
    report = out / "evidence.json"
    scan = json.loads((out / "tracks.json").read_text("utf8"))
    by_id = {s["id"]: s for s in scan["segments"]}
    data = {
        "report": str(report),
        "sha256": sha(report),
        "items": [],
        "previous": r.get("previous"),
        "regions": r["input"].get("details", []),
        "details": r.get("details", []),
        "envelopes": {p["id"]: p.get("envelope_model") for p in r["products"]},
        "missing": r.get("unresolved_views", []),
    }
    for p in r["products"]:
        for a in p["appearances"]:
            g = json.loads((out / a["geometry"]).read_text("utf8"))
            m = json.loads((out / a["motion"]).read_text("utf8"))
            # Compact contiguous coverage gaps, including intervals without
            # a matching track even if some other item stayed in view.
            gaps = []
            supported = {x["frame"] for x in by_id[a["id"]]["rows"]}
            for i in range(a["first"], a["last"] + 1):
                if i in supported:
                    continue
                if gaps and gaps[-1]["end"] + 1 == i:
                    gaps[-1]["end"] = i
                else:
                    gaps.append(
                        {"start": i, "end": i, "time": scan["frames"][i]["time_s"]}
                    )
            data["items"].append(
                dict(
                    a,
                    product=p["id"],
                    values=g["measurements"],
                    gaps=gaps,
                    windows=[
                        {
                            "start": w["first"],
                            "end": w["last"],
                            "time": w["states"][0]["time_s"],
                            "constraints": w["constraints"],
                            "series": [
                                [
                                    s["frame"],
                                    s["time_s"],
                                    s.get("value") if s["observed"] else None,
                                ]
                                for s in w["states"]
                            ]
                            if w["constraints"]
                            else [],
                        }
                        for w in m.get("projected_arcs", []) + m.get("windows", [])
                    ],
                )
            )
    config = json.dumps(data, ensure_ascii=False, allow_nan=False).replace(
        "<", r"\u003c"
    )
    html = HTML.replace("@VERSION@", str(r["version"])).replace(
        "@TOTAL@", str(r["frames"])
    )
    html = html.replace("@SEEN@", str(r["detected"])).replace(
        "@GROUPS@", str(len(r["products"]))
    )
    html = html.replace("@DATA@", config)
    (out / "Review.html").write_text(html, "utf8")


HTML = """<!doctype html>
<html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self' file: data:; media-src 'self' file:; script-src 'unsafe-inline'; style-src 'unsafe-inline'">
<title>Argoptes • Xem lại phép đo</title>
<style>
:root{color-scheme:dark;--bg:#101618;--card:#1b2327;--fg:#eff4f4;--muted:#abc0c4;--line:#334248;--accent:#77e2cb}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.48 system-ui,sans-serif}
main{max-width:1600px;margin:auto;padding:22px 3vw}header,.row,.bar,footer{display:flex;align-items:center;gap:14px;flex-wrap:wrap}
header{margin-bottom:24px}header strong{letter-spacing:2px;font-size:17px;color:var(--accent)}h1,h2,h3,p{margin:5px 0 10px}h1{font-size:clamp(21px,3vw,32px);letter-spacing:-1px}h2{font-size:18px}h3{font-size:15px}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
button,input,select,.button{border:1px solid var(--line);border-radius:7px;background:#243036;color:var(--fg);font:inherit;padding:8px 12px;cursor:pointer}
button:hover,.button:hover{border-color:var(--accent);text-decoration:none}
button.active,.action{border-color:var(--accent);color:var(--accent);background:#183632}small,.muted{color:var(--muted)}
.grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(320px,31%);gap:16px;margin:16px 0}
article,aside,details{border:1px solid var(--line);background:var(--card);border-radius:13px;padding:16px;min-width:0}
article .stage{background:#080d0e;position:relative;border-radius:8px;overflow:hidden}#mainImage,video{width:100%;height:min(53vh,650px);object-fit:contain;display:block}
#mainImage{cursor:zoom-in}#mainImage.zoom{height:auto;width:180%;max-width:none;cursor:zoom-out}.stage:has(.zoom){max-height:70vh;overflow:auto}
[hidden]{display:none!important}#strip,#tabs{display:flex;gap:8px;overflow:auto;padding:6px 0}#tabs button{flex:none}#strip button{padding:5px;min-width:110px;font-size:13px}
#strip img{width:100%;height:62px;object-fit:cover;border-radius:4px;display:block;margin-bottom:4px}
.bar{justify-content:space-between;margin:10px 0}.warn{background:#3b3220;color:#ffdc99;border-radius:8px;padding:12px}
label{display:block;margin:12px 0}input[type=text],input[type=number],select{width:100%;margin-top:5px}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}td,th{text-align:left;padding:9px 4px;border-bottom:1px solid var(--line)}td:nth-child(2){white-space:nowrap}
th,small{font-size:13px}.ok{color:var(--accent)}#mov{margin:12px 0;max-height:120px;overflow:auto}
footer{margin:18px 0;color:var(--muted)}summary{cursor:pointer}details{margin-top:14px}
.pair{display:flex;gap:10px;flex-wrap:wrap}.pair button{width:160px}.pair img{width:100%}
@media(max-width:900px){.grid{grid-template-columns:1fr}main{padding:12px}#mainImage,video{height:auto;max-height:55vh}}
</style>
<main>
<header><strong>ARGOPTES</strong><span>Kiểm tra quan sát &nbsp; / &nbsp; Bản @VERSION@</span>
<a href="survey.jpg">Bảng ảnh</a><a href="evidence.json">Báo cáo JSON</a><a href="tracks.json">Dấu vết từng khung</a></header>
<h1>Đối chiếu từng sản phẩm</h1>
<p class="muted">@GROUPS@ hồ sơ · Có vùng nghi là vật ở @SEEN@ / @TOTAL@ khung hoặc ảnh. Chọn một lần xuất hiện để kiểm tra.</p>
<details id="revision" hidden><summary>Thay đổi so với bản trước</summary><p id="affected"></p><div id="affectedRows"></div></details>
<div id="tabs"></div>
<p id="empty" hidden>Chưa tách được vật. Hãy chọn nền đơn sắc, để lộ đủ bảng chuẩn hoặc đưa trọn vật vào khung.</p>
<section id="panel">
<div id="configurations" hidden>
<h2>Các trạng thái kích thước bao</h2><p id="configSummary"></p>
<div id="states" class="row"></div>
<p id="shifts"></p><small>Chỉ tổng hợp ở các khung đã đo. Chênh lệch giữa hai lần xuất hiện chưa xác định hành trình liên tục hoặc giới hạn cơ khí.</small></div>
<div class="grid">
<article>
<div class="bar"><h2 id="title"></h2><div class="row"><button id="map" class="active">Đường đo</button><button id="raw">Ảnh gốc</button><button id="clip">Đoạn phim</button></div></div>
<div class="stage"><img id="mainImage" alt="Chi tiết khung hình"><video id="player" controls preload="metadata" hidden></video></div>
<div class="bar"><span id="stamp"></span><a id="download" target="_blank">Mở ảnh đủ cỡ ↗</a></div>
<div id="strip"></div>
<button id="roiButton">Khoanh vùng chi tiết trên ảnh gốc</button>
<label>Tìm phép đo trên đoạn này<select id="jump" aria-label="Tìm phép đo"></select></label>
<div id="gaps" class="row"></div>
<small>Chọn ảnh để xem số đo. Nhấn ảnh lớn để phóng to. Xanh lá là biên đề xuất, xanh dương là pixel, vàng là hình chiếu hoặc số đo có điều kiện.</small>
</article>
<aside><h2>Kích thước quan sát <span id="measuredAt"></span></h2><div id="quality" class="warn"></div>
<table><thead><tr><th>Đặc tính</th><th>Giá trị</th><th>Phạm vi</th></tr></thead><tbody id="values"></tbody></table>
<p id="control" class="muted"></p>
<h2>Chuyển động tương đối</h2>
<div id="timeline" hidden>
<div class="bar"><b id="point"></b><small id="refFrame"></small></div>
<svg id="trace" viewBox="0 0 300 64" width="100%" role="img" aria-label="Các giá trị đã quan sát"></svg>
<input id="cursor" type="range" min="0" step="1" style="width:100%;padding:0;accent-color:var(--accent)" aria-label="Xem trạng thái theo khung hình">
<small id="observed"></small><div id="reversals" class="row"></div></div>
<div id="mov"></div>
<small>Chỉ áp dụng cho khoảng đã quan sát. Hành trình nhìn thấy chưa xác định giới hạn cơ khí.</small>
<div class="bar"><a id="geo">Hình học ↗</a><a id="motion">Trạng thái ↗</a><a id="twin">Digital twin ↗</a></div>
</aside></div>
<details id="edit"><summary>Kiểm tra danh tính, ghép hoặc tách đoạn</summary>
<p id="reason"></p><div class="pair" id="pair"></div>
<div class="row"><label>Hồ sơ cho đoạn hiện tại<input id="pid" type="text"></label>
<label id="splitLabel">Tách từ khung số<input id="split" type="number"></label>
<label id="newLabel">Hồ sơ cho phần sau<input id="newPid" type="text"></label></div>
<label><input id="verify" type="checkbox"> Tôi đã xem các chỗ nối và xác nhận đúng cùng vật trong đoạn này.</label>
<label><input id="skip" type="checkbox"> Loại đoạn này khỏi kết quả</label>
<button id="apply">Ghi nhận chỉnh sửa đoạn này</button> <span id="saved" role="status"></span>
<label><input id="unscale" type="checkbox"> Thu hồi xác nhận vật chuẩn, mặt phẳng và trạng thái tĩnh cho lần tính lại</label>
<p>Để ghép, nhập cùng mã Product_001 cho những đoạn đã xác nhận cùng vật. Để tách, điền số khung và mã mới. Sau khi tải JSON, chọn “Nạp chỉnh sửa” trong Studio để tính lại và lưu bản mới.</p>
<button class="action" id="export">Tải chỉnh sửa JSON</button>
</details>
</section>
<details id="missing" hidden><summary>Ảnh chưa tách được vật</summary><p>Mở ảnh để kiểm tra vật bị che, mất chuẩn hoặc nằm sát mép khung.</p><div class="pair" id="missingStrip"></div></details>
<details id="zone"><summary>Kiểm tra góc trong vùng tự chọn</summary>
<p>Chọn hai góc đối diện. Phần mềm tìm các cặp cạnh trong vùng này và ghi góc chiếu lên ảnh. Nếu chọn từ ảnh chưa tách được vật, kết quả được giữ riêng để kiểm tra danh tính.</p>
<div class="pair" id="detailsList"></div>
<div style="max-width:840px;position:relative"><img style="width:100%;display:block;cursor:crosshair" id="roiImage" alt=""><div hidden id="rect" style="border:2px solid #1adac7;background:#14ffd624;position:absolute;pointer-events:none"></div></div>
<p id="roiMsg" class="muted" role="status"></p><label>Tên chi tiết<input type="text" maxlength="80" id="featureName"></label>
<label id="followControl" hidden><input id="follow" type="checkbox"> Theo dõi góc trong 24 khung trước và sau nếu còn thấy cả hai cạnh</label>
<button id="addRegion">Thêm vùng</button>
<p>Vùng sẽ phân tích ở bản kế tiếp. Bấm × để bỏ.</p><div class="row" id="queued"></div>
<p>Dùng “Nạp chỉnh sửa” trong Studio để tính lại và xem ảnh có đường đo.</p>
<button class="action" id="saveRegions">Tải chỉnh sửa JSON</button>
</details>
<footer>Đo ngoại tuyến · Kiểm tra độ phẳng, chiều cao và mốc in trước khi dùng mm. Cần phép đo độc lập cho lắp ghép.</footer>
</main>
<script>
const data=@DATA@;
const $=id=>document.getElementById(id), items=data.items, changes=Object.create(null);
const labels={length:'Chiều dài bao',width:'Chiều rộng bao',ring_outer_major:'Vòng ngoài · trục lớn',ring_outer_minor:'Vòng ngoài · trục nhỏ',ring_inner_major:'Vòng trong · trục lớn',ring_inner_minor:'Vòng trong · trục nhỏ'};
const motionText={fixed:'Giữ nguyên tương đối',slide:'Có dấu hiệu trượt',rotation:'Có dấu hiệu quay',possible_flex:'Có thể uốn'};
let a,view,index=0,syncTimeline=null;
function text(el,value){el.textContent=value}
function button(parent,label,onclick,img){
 const b=document.createElement('button');
 if(img){const photo=document.createElement('img');photo.src=img;photo.alt='';photo.loading='lazy';b.append(photo)}
 b.append(document.createTextNode(label));b.onclick=onclick;parent.append(b);return b
}
function plot(w,seek){
 syncTimeline=null;
 const c=w.constraints[0], series=w.series;
 const values=series.map(s=>s[2]).filter(Number.isFinite);
 $('timeline').hidden=!values.length;
 if(!values.length)return;
 const unit=c.unit==='deg'?'°':' '+c.unit, fmt=v=>v.toFixed(2)+unit;
 const low=Math.min(...values),high=Math.max(...values);
 const svg=$('trace'), cursor=$('cursor');
 svg.replaceChildren();
 function add(tag,attrs){
  const el=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);
  svg.append(el);return el
 }
 const x=i=>4+292*i/Math.max(1,series.length-1);
 const y=v=>high>low?58-52*(v-low)/(high-low):32;
 for(const [i,[,,v]] of series.entries()){
  if(!Number.isFinite(v))continue;
  add('circle',{cx:x(i),cy:y(v),r:1.65,fill:'var(--accent)'});
  if(i&&Number.isFinite(series[i-1][2]))add('line',{x1:x(i-1),x2:x(i),y1:y(series[i-1][2]),y2:y(v),stroke:'var(--accent)','stroke-width':1.5})
 }
 const marker=add('line',{y1:1,y2:63,stroke:'currentColor','stroke-opacity':.6});
 cursor.max=series.length-1;cursor.value=series.findIndex(s=>Number.isFinite(s[2]));
 text($('refFrame'),'Mốc #'+w.start);
 text($('observed'),(c.model==='projected_ellipse_phase'?'Ước tính góc theo quỹ đạo elip, giả định máy và đế đứng yên. ':'')+'Khoảng quan sát '+fmt(low)+' đến '+fmt(high)+' · '+values.length+'/'+series.length+' khung');
 const turns=$('reversals');turns.replaceChildren();
 for(const frame of (c.reversal_frames||[])){
  const idx=series.findIndex(s=>s[0]===frame);
  if(idx>=0)button(turns,'Đổi chiều #'+frame,()=>{cursor.value=idx;update(true)})
 }
 const update=jump=>{
  const i=Number(cursor.value),[frame,t,v]=series[i];
  marker.style.visibility='visible';
  for(const k of ['x1','x2'])marker.setAttribute(k,x(i));
  text($('point'),'#'+frame+' · '+(v==null?'Mất dấu':fmt(v)));
  if(jump){
   if($('player').hidden)show('clip');
   $('player').pause();$('player').currentTime=Math.max(0,t-a.start_s);
   text($('stamp'),'Khung #'+frame+' · '+t.toFixed(3)+' s')
  }
 };
 syncTimeline=seconds=>{
  if(seconds<series[0][1]-0.0005||seconds>series[series.length-1][1]+0.0005){
   marker.style.visibility='hidden';text($('point'),'Ngoài đoạn quan sát');return
  }
  let i=series.length-1;
  while(i>0 && series[i][1]>seconds+0.0005)i--;
  cursor.value=i; update(false)
 };
 cursor.oninput=()=>update(true); update(seek);
}
$('player').ontimeupdate=()=>{
 if($('player').hidden||!a)return;
 const t=$('player').currentTime+a.start_s;
 text($('stamp'),'Thời gian trong video gốc · '+t.toFixed(3)+' s');
 if(syncTimeline)syncTimeline(t)
};
function show(mode){
 const play=mode==='clip';$('mainImage').hidden=play;$('player').hidden=!play;
 if(play){$('player').currentTime=Math.max(0,view.time_s-a.start_s)}
 else{
  $('player').pause();$('mainImage').className='';$('mainImage').src=mode==='raw'?view.original:view.overlay;
  text($('stamp'),'Khung #'+view.frame+(view.time_s==null?'':' · '+view.time_s.toFixed(3)+' s'));
  if(syncTimeline&&view.time_s!=null)syncTimeline(view.time_s)
 }
 $('download').href=play?a.clip:$('mainImage').src;
 text($('download'),play?'Mở đoạn phim ↗':'Mở ảnh đủ cỡ ↗');
 for(const id of ['clip','map','raw'])$(id).className=id===mode?'active':'';
}
function choose(v){
 view=v;show('map');
 $('jump').value='';
 Array.from($('strip').children).forEach((b,i)=>b.className=a.views[i]===view?'active':'');
 text($('measuredAt'),'· ảnh #'+v.frame);
 const values=a.values.filter(m=>m.frame===v.frame);
 $('values').replaceChildren();
 for(const m of values){
  const tr=document.createElement('tr');
  for(const label of [labels[m.feature]||m.feature,m.value.toFixed(2)+' '+m.unit,m.unit==='px'?'Ảnh':m.conditional?'Có điều kiện':'Hình chiếu']){
   const td=document.createElement('td');text(td,label);tr.append(td)
  } $('values').append(tr)
 }
 const parts=[];
 if(a.boundary==='appearance_colour_change')parts.push('Màu đổi đột ngột. Kiểm tra xem đã đổi vật hay chỉ lật mặt hoặc đổi ánh sáng.');
 if(v.ticks)parts.push(v.ticks+' vạch khả dĩ. Xác nhận bước vạch và hai đoạn đánh số.');
 if(v.axes?.length)parts.push('Góc giữa các trục tím trên ảnh '+v.axes.map(x=>x.angle_deg.toFixed(1)+'°').join(', ')+'. Chưa xác nhận khớp.');
 if(v.native_refined===false)parts.push('Biên ước lượng. Kiểm tra xem đường xanh lá có ôm trọn vật.');
 if(v.hand)parts.push('Tay có thể che vật. Kiểm tra hai đầu đường đo.');
 if(v.clipped)parts.push('Vật chạm mép ảnh. Quay lùi lại.');
 if(!values.some(m=>m.conditional))parts.push('Chưa xác nhận kích thước thật. Hình chiếu lên bảng có thể sai khi vật nhô cao.');
 if(a.identity==='tag_collision')parts.push('Hai vật có cùng mã. Gắn mã riêng rồi kiểm tra lại.');
 if(a.joins.length&&a.identity!=='reviewed')parts.push('Kiểm tra xem các đoạn được nối có cùng vật.');
 text($('quality'),parts.join(' ')||'Đã qua kiểm tra có điều kiện. Vẫn cần đối chứng vật lý.');
 text($('control'),v.check_mm==null?'Thiếu mốc đối chiếu trên bảng.':'Sai lệch lớn nhất ở mốc kiểm tra '+v.check_mm.toFixed(3)+' mm · '+(v.board?'Qua kiểm tra hình học':'Cần xem lại bảng'));
}
function configurations(){
 const model=data.envelopes[a.product], block=$('configurations');
 block.hidden=!model||model.sequence.length<2||!model.states.length;
 if(block.hidden)return;
 const host=$('states');host.replaceChildren();
 const reason={identity:'chưa xác nhận danh tính',few_frames:'thiếu cặp số đo',ambiguous:'chưa tách được trạng thái',conflict:'số liệu mâu thuẫn',unstable:'biên chưa ổn định'};
 const shared=model.common_width_mm;
 text($('configSummary'),model.states.length+' nhóm kích thước quan sát được'+(shared==null?'':' · Rộng gần như không đổi, khoảng '+shared.toFixed(2)+' mm'));
 for(const r of model.sequence){
  const ix=items.findIndex(b=>b.product===a.product&&b.id===r.appearance);
  if(ix<0)continue;
  const label=r.state?r.state+' · '+r.length_mm.toFixed(2)+' × '+r.width_mm.toFixed(2)+' mm':(reason[r.reason]||'cần kiểm tra');
  const b=button(host,r.appearance+' · '+label,()=>{
    display(ix);
    const target=r.frames[Math.floor(r.frames.length/2)];
    const v=a.views.find(v=>v.frame===target);
    if(v)choose(v)
  });
  if(r.appearance===a.id)b.className='active'
 }
 const signed=x=>(x>0?'+':'')+x.toFixed(2);
 text($('shifts'),model.changes.map(c=>c.from_appearance+' → '+c.to_appearance+' · Dài '+signed(c.length_delta_mm)+' mm · Rộng '+signed(c.width_delta_mm)+' mm').join('  /  '));
}
function display(i){
 index=i;a=items[i];configurations();
 Array.from($('tabs').children).forEach((b,j)=>b.className=i===j?'active':'');
 text($('title'),a.product+' · '+a.id+' · #'+a.first+'–'+a.last);
 $('clip').hidden=!a.clip;$('player').removeAttribute('src');if(a.clip)$('player').src=a.clip;
 $('strip').replaceChildren();
 for(const v of a.views)button($('strip'),'#'+v.frame,()=>choose(v),v.overlay);
 const picker=$('jump');picker.replaceChildren(new Option('Chọn đặc tính và khung hình…',''));
 a.values.map((m,k)=>[m,k]).sort(([u],[v])=>u.feature.localeCompare(v.feature)||u.frame-v.frame).forEach(([m,k])=>{
  const opt=new Option((labels[m.feature]||m.feature)+' · #'+m.frame+' · '+m.value.toFixed(2)+' '+m.unit+' · '+(m.conditional?'Có điều kiện':m.unit==='px'?'Ảnh':'Ước lượng'),k);
  picker.append(opt)
 });
 picker.onchange=()=>{if(picker.value!==''){const m=a.values[Number(picker.value)];choose(a.views.find(v=>v.frame===m.frame));}};
 $('gaps').replaceChildren();
 if(a.gaps.length)text($('gaps'),'Mất dấu trong đoạn');
 for(const gap of a.gaps)button($('gaps'),'#'+gap.start+'–'+gap.end,()=>{show('clip');$('player').currentTime=Math.max(0,gap.time-a.start_s-0.2)});
 $('geo').href=a.geometry;$('motion').href=a.motion;$('twin').href=a.product+'/DigitalTwin.json';
 $('mov').replaceChildren();$('timeline').hidden=true;syncTimeline=null;
 for(const w of a.windows){
  const p=document.createElement('button');
  p.style.cssText='display:block;width:100%;text-align:left;font-size:14px';
  p.onclick=()=>{show('clip');$('player').currentTime=w.time-a.start_s;plot(w,true)};
  text(p,'#'+w.start+'–'+w.end+' · '+(w.constraints.map(c=>c.model==='projected_ellipse_phase'?'Góc ước tính theo elip':motionText[c.type]||c.type).join(', ')||'Chưa đủ dấu vết'));
  $('mov').append(p)
 }
 const active=a.windows.find(w=>w.series.some(s=>Number.isFinite(s[2])));
 if(active)plot(active,false);
 if(!a.windows.length)text($('mov'),'Ảnh đơn lẻ chưa cho biết chuyển động.');
 const edit=changes[a.id]||a;
 $('verify').checked=edit.same_item_verified===true;
 $('pid').value=edit.product;$('skip').checked=!!edit.exclude;$('split').value=edit.split??'';
 $('split').min=a.first+1;$('split').max=a.last;$('newPid').value=edit.new_product||'';
 $('splitLabel').hidden=$('newLabel').hidden=!a.clip;
 text($('reason'),(a.joins.length?'Cần xem các chỗ nối '+a.joins.map(j=>j.join('–')).join(', ')+'. ':'')+(a.possible_same.length?'So sánh với các đoạn có vẻ giống bên dưới.':'Kiểm tra trước khi đổi hồ sơ.'));
 $('pair').replaceChildren();
 for(const b of items.filter(b=>b===a||a.possible_same.includes(b.id)))button($('pair'),b.product+' · '+b.id,()=>display(items.indexOf(b)),b.views[0].overlay);
 choose(a.views[0]);
}
$('apply').onclick=()=>{
 const e={product:$('pid').value,exclude:$('skip').checked};
 if($('verify').checked){if($('split').value){text($('saved'),'Tách đoạn trước rồi xác nhận từng phần.');return}e.same_item_verified=true}
 const valid=s=>/^Product_[0-9]{3,6}$/.test(s);
 if(!valid(e.product)){text($('saved'),'Mã cần có dạng Product_001.');return}
 if($('split').value){
  e.split=Number($('split').value);e.new_product=$('newPid').value;
  if(!valid(e.new_product)||e.product===e.new_product||!$('split').checkValidity()){
    text($('saved'),'Kiểm tra số khung và mã mới.');return
  }
 }
 changes[a.id]=e;text($('saved'),'Đã ghi nhận '+a.id+' · '+Object.keys(changes).length+' chỉnh sửa.')
};
$('export').onclick=()=>{
 const blob=new Blob([JSON.stringify({report:data.report,sha256:data.sha256,changes,details:regions,invalidate_scale:$('unscale').checked},null,2)],{type:'application/json'});
 const link=document.createElement('a');link.href=URL.createObjectURL(blob);link.download='Argoptes-edits.json';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),5000)
};
for(const name of ['map','raw','clip'])$(name).onclick=()=>show(name);
$('mainImage').onclick=()=>$('mainImage').classList.toggle('zoom');
if(data.previous){
 $('revision').hidden=false;
 const rows=data.previous.affected_observations||[];
 text($('affected'),rows.length+' số đo có điều kiện cần kiểm tra lại. Các liên kết thu hồi · '+((data.previous.withdrawn_links||[]).join(', ')||'không có'));
 for(const r of rows){const x=document.createElement('p');text(x,r.product+' · '+r.appearance+' · #'+r.frame+' · '+r.feature+' · '+r.value.toFixed(2)+' '+r.unit);$('affectedRows').append(x)}
}
let selected=null, start=null;
const regions=data.regions, queueView=$('queued');
function showQueue(){
 queueView.replaceChildren();
 regions.forEach((q,k)=>button(queueView,'#'+q.frame+' · '+(q.label||'Vùng '+(k+1))+' ×',()=>{regions.splice(k,1);showQueue()}))
}
function pickRegion(v,id){
 selected={frame:v.frame,appearance:id};start=null;
 $('followControl').hidden=!id||!a.clip;$('follow').checked=false;
 $('zone').open=true;$('roiImage').src=v.original||v.thumbnail;$('rect').hidden=true;
 $('featureName').value='';
 text($('roiMsg'),'#'+v.frame+' · Bấm hai góc đối diện của vùng cần xem. Sau đó chọn Thêm vùng.');
 $('zone').scrollIntoView({behavior:'smooth',block:'start'})
}
$('roiButton').onclick=()=>pickRegion(view,a.id);
$('roiImage').onclick=e=>{
 const b=e.target.getBoundingClientRect(),x=(e.clientX-b.left)/b.width,y=(e.clientY-b.top)/b.height;
 if(!start){
   start=[x,y];selected.roi=null;
   Object.assign($('rect').style,{left:x*100+'%',top:y*100+'%',width:'4px',height:'4px'});
   $('rect').hidden=false;text($('roiMsg'),'Chọn góc đối diện.');return
 }
 const [u,v]=start;start=null;
 if(Math.abs(x-u)<0.03||Math.abs(y-v)<0.03||Math.abs(x-u)*b.width<16||Math.abs(y-v)*b.height<16){
  $('rect').hidden=true;text($('roiMsg'),'Vùng quá nhỏ. Chọn lại hai góc.');return
 }
 selected.roi=[Math.min(u,x),Math.min(v,y),Math.max(u,x),Math.max(v,y)];
 Object.assign($('rect').style,{left:selected.roi[0]*100+'%',top:selected.roi[1]*100+'%',width:Math.abs(x-u)*100+'%',height:Math.abs(y-v)*100+'%'});
 text($('roiMsg'),'#'+selected.frame+' · Đã chọn vùng. Bấm vào ảnh để chọn lại.')
};
$('addRegion').onclick=()=>{
 if(!selected?.roi||regions.length>=48){text($('roiMsg'),'Cần hai góc. Tối đa 48 vùng.');return}
 const extra=$('follow').checked&&!$('followControl').hidden?{follow_frames:24}:{};
 regions.push({...selected,label:$('featureName').value,...extra});showQueue();
 selected.roi=null;$('rect').hidden=true;text($('roiMsg'),'Đã thêm vùng. Tải chỉnh sửa rồi nạp trong Studio để phân tích.')
};
$('saveRegions').onclick=()=>$('export').click();
showQueue();
for(const r of data.details){
 const link=document.createElement('a');link.href=r.overlay;link.target='_blank';
 const img=document.createElement('img');img.src=r.overlay;img.style.width='248px';img.alt='Vùng đã chọn';
 link.append(img,document.createElement('br'),document.createTextNode('#'+r.frame+' · '+r.label+' · '+(r.axes_deg.map(x=>x.toFixed(2)+'°').join(', ')||((r.warnings||[]).includes('UNREGISTERED_GRID')?'Không tách được đường in trên bảng':'Chưa đủ bằng chứng'))));
 const proof=document.createElement('a');proof.href=r.evidence;text(proof,'Trục và điểm ảnh ↗');
 const card=document.createElement('div');card.append(link,document.createElement('br'),proof);$('detailsList').append(card);
 if(r.follow){
   const f=r.follow, samples=f.samples;
   const info=document.createElement('p'); card.append(info);
   if(samples.length){
     const slider=document.createElement('input');slider.type='range';slider.min=0;slider.max=samples.length-1;
     slider.setAttribute('aria-label','Xem góc chiếu theo khung hình');slider.style.width='100%';
     const shot=document.createElement('img'), ref=document.createElement('a');ref.target='_blank';
     shot.style.width='100%';shot.alt='Hai trục theo dõi';ref.append(shot);
     slider.oninput=()=>{
       const sample=samples[Number(slider.value)];
       text(info,'Góc chiếu #'+sample.frame+' · '+sample.angle_deg.toFixed(2)+'° · '+samples.length+' khung');
       ref.href=shot.src=sample.overlay
     };
     slider.value=Math.max(0,samples.findIndex(s=>s.frame===r.frame));
     card.append(slider,ref);slider.oninput()
   }else text(info,'Chưa theo dõi được góc. Chọn vùng thấy rõ hai cạnh và ít bị che.');
 }
}

if(data.details.length)$('zone').open=true;
for(const x of data.missing){
 $('missing').hidden=false;
 const link=document.createElement('a');link.href=x.thumbnail;link.target='_blank';
 const image=document.createElement('img');image.src=x.thumbnail;image.style.width='230px';image.alt='Ảnh #'+x.frame;
 link.append(image,document.createElement('br'),document.createTextNode('#'+x.frame));const card=document.createElement('div');card.append(link);button(card,'Khoanh vùng',()=>pickRegion(x,null));$('missingStrip').append(card)
}
items.forEach((a,i)=>button($('tabs'),a.product+' · '+a.id,()=>display(i)));
if(items.length)display(0);else{$('panel').hidden=true;$('empty').hidden=false}
</script></html>"""
