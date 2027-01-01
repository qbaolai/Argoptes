"""Scoped summaries for agents, local evidence receipts and a human-readable view."""

import hashlib
import json
from html import escape
from pathlib import Path

from vision4 import check


def digest(p):
    with Path(p).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


MANAGED = {
    "ruler",
    "rangefit",
    "holes",
    "rig",
    "cadcheck",
    "pattern",
    "stepcal",
    "network",
}


def checked(receipt, root, *, actions=MANAGED, depth=0):
    """Only consume pinned reports produced by this engine in this data directory."""
    p = Path(receipt["report"]).resolve()
    check(
        depth <= 1
        and p.parent.parent == root.resolve()
        and p.name == "evidence.json"
        and p.is_file(),
        "Use a local report receipt",
    )
    raw = p.read_bytes()
    check(hashlib.sha256(raw).hexdigest() == receipt["sha256"], "Report has changed")
    doc = json.loads(raw)
    r = doc["result"]
    check(
        r["action"] in actions
        and r.get("agent", {}).get("schema") == 1
        and Path(r["report"]).resolve() == p,
        "Unsupported report or wrong location",
    )
    for name, expected in r["sha256"].items():
        check(digest(name) == expected, "Source changed: " + name)
    for name, expected in r["output_sha256"].items():
        dest = (p.parent / name).resolve()
        check(
            dest.parent == p.parent and dest.name == name and digest(dest) == expected,
            "Output changed: " + name,
        )
    page = p.with_name("Review.html")
    check(
        page.resolve().parent == p.parent and digest(page) == r["review_sha256"],
        "Review page changed",
    )
    if r["action"] in {"cadcheck", "pattern"}:
        for item in doc["input"]["receipts"]:
            checked(item, root, actions={"holes", "rig"}, depth=depth + 1)
    return doc


def brief(receipt, root):
    doc = checked(receipt, root)
    r = doc["result"]
    return dict(
        **r["agent"],
        receipt=receipt,
        review=str(Path(r["report"]).with_name("Review.html")),
    )


def contract(action, o, r):
    """No unqualified mm fallback. Raw results remain available for diagnosis."""
    scope = "none"
    reason = "REVIEW_REQUIRED"
    next_step = "Inspect the highlighted observations."
    values = []
    if action == "ruler":
        cal = r["scale"]
        dec = cal["decision"]
        reason, scope, next_step = dec["reason"], dec["scope"], dec["next"]
        if dec["state"] == "conditional":
            for i, s in enumerate(cal["segments"]):
                if s.get("conditional_mm") is not None:
                    mark = o["views"][0]["segments"][i]
                    values.append(
                        {
                            "id": f"S{i + 1}",
                            "length_mm": s["conditional_mm"],
                            "layer": "map1",
                            "endpoints_px": [mark["a"], mark["b"]],
                        }
                    )
            if not values:
                scope = "none"
                next_step = (
                    "Select a separate measurement on the verified part of this ruler."
                )
    elif action in {"holes", "pattern"}:
        if r["features"] and r["scope"] == "checked_plane_only":
            scope = "checked_plane_only"
            reason = "RIM_CANDIDATES"
            values = [
                {
                    **{
                        k: f[k] for k in ("id", "center_mm", "diameter_mm", "center_px")
                    },
                    "layer": "map1",
                }
                for f in r["features"]
            ]
            next_step = "Inspect each rim and verify coplanarity. Exclude countersinks, shadows and non-holes."
        else:
            reason = "NO_USABLE_RIMS"
            next_step = "Check rim contrast, diameter range and control coverage."
    elif action == "rig":
        next_step = r["next_action"]
        reason = "GEOMETRY_UNRESOLVED"
        if r["status"] == "checks_passed":
            scope = "checked_rig_only"
            reason = "CONTROL_CHECKS_PASSED"
            for i, s in enumerate(r["dimensions"]["lengths"]):
                values.append(
                    {
                        "id": f"L{i + 1}",
                        "ids": s["ids"],
                        "length_mm": s["mm"],
                        "layer": s.get("layers", ["map1"])[0],
                        "layers": s.get("layers", ["map1"]),
                    }
                )
    elif action in {"rangefit", "stepcal"}:
        if r["estimate"] is not None:
            scope = "conditional_cylinder"
            reason = "MODEL_DEPENDENT"
            values = [
                {
                    "id": "D",
                    "diameter_mm": r["estimate"]["diameter_mm"],
                    "layer": "map1",
                }
            ]
            next_step = "Confirm contact, circularity and ruler elevation. Check the straight barrel with a caliper."
        else:
            reason = r.get("reason", "DEPTH_UNRESOLVED")
            next_step = r.get(
                "next_action",
                "Check barrel diameter directly or use a known-height reference.",
            )
    elif action == "network":
        reason = "FORECAST_ONLY"
        plans = r["ranked_views"]
        if plans:
            next_step = (
                "Compare assumptions for proposed view "
                + plans[0]["view"]
                + " before capturing."
            )
        if r.get("inconsistent"):
            reason = "INCONSISTENT_NETWORK"
            next_step = "Resolve conflicting observations before using the forecast."
    elif action == "cadcheck":
        reason = r["reason"]
        scope = "comparison_only"
        next_step = r["next_action"]
        # A discrepancy against nominal is not a dimension for use in a model.
    extra = {}
    if action == "network" and not r["inconsistent"]:
        extra["ranked_forecasts"] = [
            {
                k: p[k]
                for k in (
                    "view",
                    "seconds",
                    "visibility",
                    "goal_sd_after_success_mm",
                    "expected_gain_mm2_per_second",
                )
            }
            for p in r["ranked_views"][:3]
        ]
    if action == "pattern":
        reason = r["reason"]
        next_step = (
            "Review correspondences and confirm scale before using a layout hypothesis."
        )
        extra["parent_receipts"] = r["parent_receipts"]
        extra["layout_hypothesis"] = {
            k: v for k, v in r["layout"].items() if k != "stations"
        }
        for v, f in zip(values, r["features"], strict=True):
            v.update(
                {
                    k: f[k]
                    for k in (
                        "layers",
                        "observed_ids",
                        "xy_span_mm",
                        "diameter_span_mm",
                    )
                }
            )
    elif action == "cadcheck":
        extra["flags"] = [
            {k: i[k] for k in ("id", "state", "layer")}
            for i in r["comparisons"]
            if i["state"] != "within_screen"
        ]
    return {
        **extra,
        "schema": 1,
        "action": action,
        "status": "review",
        "cad_write": False,
        "scope": scope,
        "reason": reason,
        "next_action": next_step,
        "conditional_observations": values,
        "warnings": r.get("issues", []),
        "layers": sorted(
            k[:-4]
            for k in r["output_sha256"]
            if k.startswith("map") and k.endswith(".png")
        ),
    }


# Only the human-readable report is localised. Keep the agent contract and
# the original diagnostic codes available verbatim for audit and support.
_ACTIONS = {
    "ruler": ("Ruler measurements", "Đo theo thước"),
    "rangefit": ("Cylinder diameter", "Đường kính thân trụ"),
    "stepcal": (
        "Diameter from two reference heights",
        "Đo đường kính với hai mốc cao độ",
    ),
    "holes": ("Hole centres and diameters", "Tâm và đường kính lỗ"),
    "pattern": ("Hole layout across views", "Bố trí lỗ qua các góc chụp"),
    "rig": ("3D distances", "Khoảng cách trong không gian 3D"),
    "cadcheck": ("Comparison with CAD", "Đối chiếu với CAD"),
    "network": ("Plan your next photo", "Chọn góc chụp tiếp theo"),
}

_GUIDANCE = {
    "PITCH_PLAUSIBLE": (
        "The tick spacing agrees with the numbered marks. Only use distances along the ruler axis. Check both endpoints on the image.",
        "Khoảng cách vạch khớp với số in trên thước. Chỉ dùng số đo dọc theo trục thước. Kiểm tra cả hai đầu đoạn đo trên ảnh.",
    ),
    "NEED_NUMBERED_SPAN": (
        "Mark two numbered ticks at least 20 intervals apart and enter their difference in mm. If spacing was inferred, add a second, separate interval.",
        "Chọn hai vạch có số cách nhau ít nhất 20 khoảng chia và nhập độ chênh theo mm. Nếu phần mềm tự suy ra bước chia, hãy thêm một đoạn khác để đối chiếu.",
    ),
    "MULTIPLE_ROWS": (
        "Several rows of ticks are visible. Crop to one row and confirm its units.",
        "Ảnh có nhiều hàng vạch. Khoanh vùng một hàng rồi kiểm tra đơn vị trên thước.",
    ),
    "SHORT_CONTROL": (
        "Use two numbered ticks at least 20 intervals apart for each check.",
        "Mỗi đoạn kiểm tra cần hai vạch có số cách nhau ít nhất 20 khoảng chia.",
    ),
    "REUSED_CONTROL": (
        "Choose a separate numbered span outside the interval used to set the scale.",
        "Chọn một đoạn có số nằm ngoài đoạn đã dùng để hiệu chuẩn.",
    ),
    "SCALE_CONFLICT": (
        "The tick count disagrees with the printed scale. Check the units and the distance between adjacent ticks.",
        "Số vạch đếm được lệch so với số in trên thước. Kiểm tra đơn vị và khoảng cách giữa hai vạch liền nhau.",
    ),
    "WEAK_HALF_TICKS": (
        "Faint marks may have been skipped. Refocus on the smallest divisions and use even light.",
        "Một số vạch mờ có thể bị bỏ sót. Lấy nét vào vạch chia nhỏ nhất và chiếu sáng đều.",
    ),
    "AMBIGUOUS_COUNT": (
        "Mark the centre of each numbered tick or enter the known tick spacing.",
        "Đánh dấu đúng tâm từng vạch có số hoặc nhập bước chia đã biết.",
    ),
    "RIM_CANDIDATES": (
        "Inspect the rim of each hole on the reference plane. Exclude shadows, bevels and countersinks before using a diameter.",
        "Kiểm tra mép từng lỗ trên mặt phẳng chuẩn. Loại bóng đổ, mép vát và miệng loe trước khi dùng đường kính.",
    ),
    "NO_USABLE_RIMS": (
        "Check the diameter range and reference points. Retake the photo with the complete rims in focus.",
        "Kiểm tra dải đường kính và các điểm chuẩn. Chụp lại sao cho toàn bộ mép lỗ rõ nét.",
    ),
    "REPEATED_RIMS": (
        "Match the same rim in each photo. A small spread across photos can still hide a shared scale error.",
        "Đối chiếu đúng mép của từng lỗ qua các ảnh. Dù độ chênh nhỏ, các ảnh vẫn có thể cùng sai tỉ lệ.",
    ),
    "PARTIAL_OR_CONFLICT": (
        "Some rims are missing or disagree. Check correspondence.csv and recapture obscured edges before inferring the layout.",
        "Một số mép lỗ bị thiếu hoặc không khớp. Xem correspondence.csv và chụp lại phần bị che trước khi suy ra bố trí lỗ.",
    ),
    "CONTROL_CHECKS_PASSED": (
        "Match the endpoint IDs across views and verify critical distances with a separate instrument. Checks apply only to these landmarks.",
        "Đối chiếu mã điểm ở hai đầu qua các ảnh rồi đo lại kích thước quan trọng bằng dụng cụ độc lập. Kết quả chỉ áp dụng cho các điểm đã đánh dấu.",
    ),
    "GEOMETRY_UNRESOLVED": (
        "Check that point IDs match across views and the object stayed fixed relative to the references. Inspect lens correction and independent marks.",
        "Kiểm tra mã điểm giữa các ảnh và vị trí vật so với mốc chuẩn. Kiểm tra lại hiệu chỉnh méo ống kính và các điểm đối chứng.",
    ),
    "MODEL_DEPENDENT": (
        "Check that the straight body is circular and rests on the support. Verify the reference height and measure the same section with a caliper.",
        "Kiểm tra thân trụ có tiết diện tròn và nằm sát mặt đỡ. Xác nhận độ cao của vạch chuẩn và đo lại cùng tiết diện bằng thước cặp.",
    ),
    "DEPTH_UNRESOLVED": (
        "The photos do not resolve the distance to the cylinder. Use a known-height reference or measure the diameter with a caliper.",
        "Ảnh chưa đủ để xác định khoảng cách đến thân trụ. Dùng mốc có độ cao đã biết hoặc đo đường kính bằng thước cặp.",
    ),
    "SHORT_HEIGHT_CHECK": (
        "Use an independent reference at an intermediate height, at least as long as the cylinder diameter.",
        "Dùng đoạn đối chứng ở độ cao trung gian, dài ít nhất bằng đường kính thân trụ.",
    ),
    "OUTSIDE_HEIGHT_RANGE": (
        "Use reference levels below and above the centre of the cylinder. Verify the height of the printed marks.",
        "Đặt hai mốc chuẩn bên dưới và bên trên tâm thân trụ. Đo lại độ cao thực của các vạch in.",
    ),
    "WEAK_HEIGHT_SIGNAL": (
        "Increase the separation between reference heights. Aim the camera perpendicular to the support.",
        "Tăng chênh lệch độ cao giữa hai mốc. Hướng máy ảnh vuông góc với mặt đỡ.",
    ),
    "FORECAST_ONLY": (
        "Check the assumed time, visibility and precision before choosing a view. A higher gain means a larger expected reduction in variance per second.",
        "Kiểm tra thời gian, khả năng nhìn rõ và độ chính xác dự kiến trước khi chọn góc chụp. Mức cải thiện cao hơn nghĩa là phương sai dự kiến giảm nhiều hơn mỗi giây.",
    ),
    "INCONSISTENT_NETWORK": (
        "The input measurements disagree. Check the shared references and repeat the conflicting observations before ranking views.",
        "Các số đo đầu vào không nhất quán. Kiểm tra mốc chung và đo lại các đoạn mâu thuẫn trước khi xếp hạng góc chụp.",
    ),
    "CHECK_DISCREPANCIES": (
        "Review flagged rows against the images and measure again. Signed differences are observation minus nominal.",
        "Kiểm tra các dòng được đánh dấu trên ảnh và đo lại. Độ lệch có dấu bằng số đo trừ đi giá trị thiết kế.",
    ),
    "SINGLE_OBSERVATION": (
        "Only one set of measurements is available. Repeat from a different pose and check the same physical datums.",
        "Mới có một bộ số đo. Đo lại từ góc khác và giữ nguyên mốc chuẩn trên vật.",
    ),
    "SCREEN_CONSISTENT": (
        "Compared features are within the review threshold. Verify physical datums and inspect hidden geometry separately.",
        "Các đặc trưng đã đối chiếu nằm trong ngưỡng xem xét. Kiểm tra mốc thực và đo riêng các phần bị che.",
    ),
}


def _bi(en, vi):
    return f'<span lang="en">{escape(str(en))}</span><span lang="vi">{escape(str(vi))}</span>'


def _guide(r):
    a = r["agent"]
    reason = a["reason"]
    if (
        reason == "DEPTH_UNRESOLVED"
        and not r.get("fallback")
        and r.get("magnification_ratio", 0) < 1.2
    ):
        return _bi(
            "Take a closer view with the same lens and resolution. Keep both straight sides in frame and verify that the ruler looks larger.",
            "Chụp gần hơn, giữ nguyên ống kính và độ phân giải. Giữ cả hai cạnh thẳng trong ảnh và kiểm tra xem các vạch thước có hiện lớn hơn không.",
        )
    if r["action"] == "rig" and reason == "GEOMETRY_UNRESOLVED":
        flags = " ".join(a["warnings"])
        if any(
            s in flags for s in ("Weak ray", "Unresolved track", "High sensitivity")
        ):
            return _bi(
                "Move sideways to get views 30–50° apart. Keep the same points in focus.",
                "Dịch máy sang bên để hai góc chụp cách nhau 30–50°. Giữ rõ nét cùng một bộ điểm.",
            )
        if "bar" in flags:
            return _bi(
                "Check print scale and tier spacing. Add independent bars along the measured directions, including depth.",
                "Kiểm tra tỉ lệ bản in và khoảng cách giữa hai tầng. Thêm đoạn chuẩn độc lập theo các hướng đo, kể cả chiều sâu.",
            )
        if "outside" in flags:
            return _bi(
                "Move the reference points so they surround the part in all three dimensions.",
                "Đặt các điểm chuẩn bao quanh chi tiết theo cả ba chiều.",
            )
        if "shared view" in flags:
            return _bi(
                "Capture both ends of each distance together in at least one photo.",
                "Với mỗi đoạn đo, hãy chụp ít nhất một ảnh thấy rõ cả hai đầu.",
            )
    if (
        r["action"] == "ruler"
        and reason == "PITCH_PLAUSIBLE"
        and not a["conditional_observations"]
    ):
        return _bi(
            "The spacing is plausible. Select a separate segment along the ruler, away from the check marks.",
            "Bước chia phù hợp. Chọn đoạn đo khác dọc theo thước, tránh các vạch đã dùng để đối chứng.",
        )
    if reason in ("SIDE_RESIDUAL", "NONPARALLEL_SIDES"):
        return _bi(
            "Trace both straight, parallel sides over the same section. Avoid the cap and tapered ends.",
            "Đánh dấu hai cạnh thẳng song song trên cùng đoạn thân. Tránh phần nắp và hai đầu thuôn.",
        )
    if r["action"] == "stepcal" and reason not in _GUIDANCE:
        return _bi(
            "Recheck both heights and the independent scale between them. Photograph the support straight on, without lens distortion.",
            "Đo lại cả hai cao độ và đoạn đối chứng ở giữa. Chụp vuông góc với mặt đỡ và hiệu chỉnh méo ống kính.",
        )
    return _bi(
        *_GUIDANCE.get(
            reason, (a["next_action"], "Xem hướng dẫn và cảnh báo gốc ở mục chẩn đoán.")
        )
    )


_CAD_STATES = {
    "within_screen": ("Within threshold", "Trong ngưỡng"),
    "flag": ("Above threshold", "Vượt ngưỡng"),
    "control_too_coarse": ("Control too coarse", "Chuẩn đo chưa đủ chính xác"),
    "ambiguous": ("Multiple matches", "Nhiều khả năng khớp"),
    "unassigned": ("Unmatched rim", "Mép lỗ chưa ghép được"),
    "unobserved": ("No clear match", "Chưa xác định được"),
    "design_conflict": ("Check CAD dimensions", "Kiểm tra kích thước CAD"),
    "view_conflict": ("Views disagree", "Các ảnh không khớp"),
}

_FIELDS = {
    "length_mm": ("Length", "Chiều dài"),
    "diameter_mm": ("Diameter", "Đường kính"),
    "center_mm": ("Centre X, Y", "Tâm X, Y"),
    "xy_span_mm": ("Centre spread", "Độ chênh tâm"),
    "diameter_span_mm": ("Diameter spread", "Độ chênh đường kính"),
}


def _table(headings, rows):
    labels = [_bi(*h) for h in headings]
    names = "".join(f'<th scope="col">{h}</th>' for h in labels)
    body = []
    for alert, first, *cells in rows:
        style = ' class="flag"' if alert else ""
        columns = "".join(
            f'<td><small aria-hidden="true">{heading}</small><div>{value}</div></td>'
            for heading, value in zip(labels[1:], cells, strict=True)
        )
        body.append(f'<tr{style}><th scope="row">{first}</th>{columns}</tr>')
    return f'<div class="scroll"><table><thead><tr>{names}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def _readings(r, layers):
    a = r["agent"]
    if r["action"] == "network":
        plans = a.get("ranked_forecasts", [])
        if not plans:
            return (
                ""
                if r["inconsistent"]
                else "<p>"
                + _bi(
                    "No proposed views to rank. Add possible viewpoints and their time costs.",
                    "Chưa có góc chụp để xếp hạng. Thêm các góc dự kiến và thời gian chụp.",
                )
                + "</p>"
            )
        return _table(
            [
                ("View", "Góc chụp"),
                ("Time · s", "Thời gian · s"),
                ("Visibility", "Khả năng nhìn rõ"),
                ("Gain · mm²/s", "Cải thiện · mm²/s"),
            ],
            [
                (
                    False,
                    escape(str(p["view"])),
                    f"{p['seconds']:g}",
                    f"{p['visibility']:.1%}",
                    f"{p['expected_gain_mm2_per_second']:.5g}",
                )
                for p in plans
            ],
        )

    cad = r["action"] == "cadcheck"
    rows = []
    for item in r["comparisons"] if cad else a["conditional_observations"]:
        names = item.get("layers", [item["layer"]])
        views = " ".join(
            f'<a href="#{name}">{_bi("View", "Ảnh")} {name[3:]}</a>'
            for name in names
            if name in layers
        )
        identifier = escape(str(item["id"]))
        alert = False
        if cad:
            state = item["state"]
            alert = state != "within_screen"
            info = _bi(*_CAD_STATES.get(state, (state, state)))
            val = str(item["finding"])
            if "distance_mm" in item:
                value = _bi(
                    val,
                    f"Khoảng cách {item['distance_mm']:.3f}, lệch {item['distance_delta_mm']:+.3f}",
                )
            elif "center_error_mm" in item:
                value = _bi(
                    val,
                    f"Lệch tâm {item['center_error_mm']:.3f}, lệch đường kính {item['diameter_delta_mm']:+.3f}",
                )
            else:
                value = _bi(val, "Xem ảnh và đối chiếu mã điểm")
        else:
            values = []
            for k, caption in _FIELDS.items():
                if k in item:
                    v = item[k]
                    text = ", ".join(
                        f"{x:.3f}" for x in (v if isinstance(v, list) else [v])
                    )
                    values.append(f"{_bi(*caption)} <strong>{text}</strong>")
            value = "<br>".join(values)
            ids = item.get("observed_ids") or item.get("ids")
            xy = item.get("endpoints_px") or (
                [item["center_px"]] if "center_px" in item else []
            )
            info = (
                " · ".join(escape(str(v)) for v in ids)
                if ids
                else " → ".join(f"({x:.2f}, {y:.2f})" for x, y in xy)
            )
        rows.append((alert, identifier, value, info or "—", views or "—"))
    if not rows:
        return ""
    return _table(
        [
            ("ID", "Mã"),
            ("Finding · mm", "Đối chiếu · mm")
            if cad
            else ("Measurement · mm", "Số đo · mm"),
            ("Review", "Đánh giá")
            if cad
            else ("Points · px or IDs", "Điểm · px hoặc mã"),
            ("Images", "Ảnh"),
        ],
        rows,
    )


def _summary(r):
    action, a = r["action"], r["agent"]
    n = len(a["conditional_observations"])
    if action == "cadcheck":
        kind = "comparison"
        tag = _bi("Comparison only", "Chỉ đối chiếu")
        nflag = len(a["flags"])
        text = _bi(
            f"{nflag} of {len(r['comparisons'])} rows flagged. These differences are for review only.",
            f"{nflag} trong {len(r['comparisons'])} dòng cần xem lại. Chỉ dùng độ lệch để đối chiếu.",
        )
    elif action == "network":
        kind = "forecast"
        tag = _bi("Forecast only", "Chỉ dự báo")
        text = (
            _bi(
                "Input measurements disagree. Recommendations are withheld.",
                "Số đo đầu vào mâu thuẫn. Chưa thể đề xuất góc chụp.",
            )
            if r["inconsistent"]
            else _bi(
                "Estimates help prioritise the next photo. They do not establish a dimension.",
                "Dự báo giúp chọn ảnh nên chụp tiếp. Không dùng để xác định kích thước.",
            )
        )
    elif n:
        kind = "conditional"
        tag = _bi("Conditional measurements", "Số đo có điều kiện")
        text = _bi(
            "Check the marked points and edges before using the values below.",
            "Kiểm tra các điểm và đường đã đánh dấu trước khi dùng số liệu.",
        )
    else:
        kind = "withheld"
        tag = _bi("No usable measurements", "Chưa có số đo đủ điều kiện")
        text = _bi(
            "No dimensions were released. Numbers on images or in logs are for diagnosis only.",
            "Chưa có kích thước để sử dụng. Các con số trên ảnh hoặc trong nhật ký chỉ phục vụ kiểm tra lỗi.",
        )
    return f'<div class="notice {kind}"><h2>{tag}</h2><p>{text}</p><p><strong>{_bi("Next step", "Bước tiếp theo")}</strong> · {_guide(r)}</p></div>'


def _notes(r):
    if r["action"] == "ruler":
        reused = [
            f"S{i}"
            for i, item in enumerate(r["scale"].get("segments", []), 1)
            if item.get("reason") == "REUSED_ENDPOINT"
        ]
        if reused:
            return (
                '<p class="flag">'
                + ", ".join(reused)
                + " · "
                + _bi(
                    "Excluded because a check endpoint was reused. Pick separate endpoints.",
                    "Đã loại vì dùng lại điểm mốc đối chứng. Chọn hai đầu đoạn đo khác.",
                )
                + "</p>"
            )
    if r["action"] == "pattern":
        m = r["layout"]
        if m["status"] == "candidate":
            x, y = m["center_mm"]
            return f"""<p class="note"><strong>{_bi("Possible pitch circle", "Giả thuyết đường tròn chia")} · Ø {m["pcd_mm"]:.3f} mm</strong><br>
{_bi("Observed centres", "Số tâm quan sát được")} {m["station_count"]} · {_bi("Pitch", "Bước góc")} {m["pitch_deg"]:.2f}° ·
 X {x:.3f} mm · Y {y:.3f} mm · {_bi("Phase", "Góc pha")} {m["phase_deg"]:.2f}°<br>
{_bi("Check for hidden holes and confirm the design before modelling.", "Kiểm tra các lỗ bị che và đối chiếu thiết kế trước khi dựng hình.")}</p>"""
        return (
            '<p class="flag">'
            + _bi(
                "No complete pitch circle established.",
                "Chưa xác định được đường tròn chia đầy đủ.",
            )
            + " · "
            + escape(m["reason"])
            + "</p>"
        )
    return ""


_STYLE = """
*{box-sizing:border-box}
html{background:#f4f7fa;color:#152938;font:16px/1.55 "Segoe UI",system-ui,sans-serif;scroll-padding:14px}
body{max-width:1100px;margin:auto;padding:0 clamp(14px,4vw,42px) 36px;overflow-wrap:anywhere}
html[lang=en] span[lang=vi],html[lang=vi] span[lang=en]{display:none}
header,.bar{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
header{padding:18px 0;border-bottom:1px solid #cedae1}
.brand{font-size:19px;letter-spacing:.08em;border-left:5px solid #007c73;padding-left:10px}
small,footer,details{color:#475d6e;font-size:.9rem}
button{border:1px solid #becfd7;background:white;padding:7px 12px;cursor:pointer;color:inherit;font:inherit;font-size:.9rem;border-radius:8px}
button[aria-pressed=true]{background:#007c73;color:white;border-color:#007c73;font-weight:600}
:focus-visible{outline:3px solid #1166c2;outline-offset:3px}
h1,h2,p{margin:0}
h1{font-size:clamp(24px,4vw,34px);letter-spacing:-.025em;line-height:1.2;margin:22px 0 16px}
h2{font-size:1.12rem}
p+p,h2+p{margin-top:6px}
.notice,.note,.scroll,details,.tile{background:#fff;border:1px solid #d5e0e6;border-radius:12px}
.notice,.note,details,p.flag{padding:16px 20px}
.notice{border-left:5px solid #cc820f}
.notice h2{color:#844903}
.conditional,.forecast{border-left-color:#007c73}
.conditional h2,.forecast h2{color:#00635c}
.note{background:#e2f4f1}
.flag{background:#fff2d9;color:#744406}
p.flag{border-radius:10px}
a,summary{color:#00675f;font-weight:600;text-underline-offset:3px}
a:hover,summary:hover{text-decoration-thickness:2px}
summary{cursor:pointer}
main>*+*,footer{margin-top:16px}
.scroll{overflow-x:auto}
table{font-size:.94rem;width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
td,th{padding:11px 15px;text-align:left;vertical-align:top;border-bottom:1px solid #dde6eb}
thead{background:#e8eff4;color:#384e60}
th,td{min-width:8em}
th:first-child{min-width:4em;max-width:14em}
td small{display:none}
td a,footer a{display:inline-block;white-space:nowrap;padding-right:10px}
nav{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(160px,100%),1fr));gap:12px;margin-top:10px}
.tile{padding:8px;text-decoration:none;font-size:.9rem}
.tile:hover{border-color:#007c73}
img{width:100%;height:auto;display:block;border-radius:7px}
.tile img{height:115px;object-fit:contain;background:#eff4f7;margin-bottom:6px}
details p{margin-top:10px}
ul{padding-left:20px;margin-bottom:0}
section{margin-top:26px}
section:target{outline:3px solid #007c73;outline-offset:6px}
section img{margin-top:8px}
footer{padding:16px 0;border-top:1px solid #cbd9df}
@media screen and (max-width:540px){
nav{grid-template-columns:repeat(2,minmax(0,1fr))}.notice,.note,details,p.flag{padding:12px}.tile img{height:92px}
thead{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
table,tbody,tr,th{display:block}
tr{padding:10px 12px;border-bottom:1px solid #ccd8df}
td,th{border:0;padding:3px 0}
td{display:grid;grid-template-columns:35% 1fr;gap:8px}
td small{display:block}td a{padding-bottom:5px}
}
@media print{html{background:white;font-size:11pt}nav,button,.bar a,.language{display:none}.scroll{overflow:visible}th,td,th:first-child{min-width:0}tr,section,.notice{break-inside:avoid}}
"""

_LANGUAGE = """
const buttons = document.querySelectorAll('button[data-lang]');
function select(lang) {
    document.documentElement.lang = lang;
    buttons.forEach(b => b.setAttribute('aria-pressed', b.dataset.lang === lang));
}
buttons.forEach(b => b.addEventListener('click', () => select(b.dataset.lang)));
select(navigator.language.toLowerCase().startsWith('vi') ? 'vi' : 'en');
document.querySelector('.language').hidden = false;
"""


def review_page(folder, r):
    a = r["agent"]
    title = _ACTIONS[r["action"]]
    # References belong to this report. Avoid embedding source paths or
    # relying on the absolute location of the user's evidence directory.
    layers = sorted(
        (
            k
            for k in a["layers"]
            if k.startswith("map") and k[3:].isascii() and k[3:].isdigit()
        ),
        key=lambda k: int(k[3:]),
    )
    files = "".join(
        f'<a href="{escape(k)}">{escape(k)}</a>'
        for k in sorted(r["output_sha256"])
        if k.endswith(".csv") and k[:-4].replace("_", "").isalnum()
    )
    details = "".join(
        f"<li>{escape(str(s))}</li>"
        for s in [*a["warnings"], *r.get("assumptions", [])]
    )
    gallery = ""
    if layers:
        thumbs = "".join(
            f'<a class="tile" href="#{k}"><img loading="lazy" src="{k}.png" alt="">{_bi("View", "Ảnh")} {k[3:]}</a>'
            for k in layers
        )
        gallery = f"""<div><h2>{_bi("Marked images", "Ảnh có đánh dấu")}</h2>
<small>{_bi("Choose a view, then open the image at full resolution.", "Chọn ảnh để xem các dấu đo. Nhấn vào ảnh lớn để mở ở độ phân giải gốc.")}</small>
<nav>{thumbs}</nav></div>"""
    maps = "".join(
        f"""<section id="{k}" tabindex="-1"><div class="bar"><h2>{_bi("View", "Ảnh")} {k[3:]}</h2>
<a href="#top">↑ {_bi("Overview", "Tổng quan")}</a></div>
<a href="{k}.png"><img loading="lazy" alt="{k}.png" src="{k}.png">{_bi("Open full image", "Mở ảnh đầy đủ")} ↗</a></section>"""
        for k in layers
    )
    path = folder / "Review.html"
    path.write_text(
        f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Argoptes · {escape(title[0])}</title><style>{_STYLE}</style></head>
<body id="top"><header><strong class="brand">ARGOPTES</strong>
<div hidden class="language"><button data-lang="vi" lang="vi">Tiếng Việt</button> <button data-lang="en" lang="en">English</button></div></header>
<script>{_LANGUAGE}</script>
<h1>{_bi(*title)}</h1>
<main>{_summary(r)}{_notes(r)}{_readings(r, layers)}{gallery}
<details><summary>{
            _bi("Original diagnostics and warnings", "Chẩn đoán và cảnh báo gốc")
        }</summary>
<p><code>{escape(a["reason"])} · {escape(a["scope"])} · {
            escape(folder.name[:8])
        }</code></p>
<p lang="en">{escape(a["next_action"])}</p><ul lang="en">{details}</ul></details>
{maps}</main>
<footer><p><a href="evidence.json">evidence.json</a>{files}</p>
<p>{
            _bi(
                "Verify the receipt again if any file changes. This report does not edit CAD or certify tolerances.",
                "Xác minh lại báo cáo nếu có tệp thay đổi. Báo cáo này không sửa CAD hay chứng nhận dung sai.",
            )
        }</p></footer>
</body></html>""",
        encoding="utf8",
    )
    return digest(path)
