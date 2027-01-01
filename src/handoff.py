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


def review_page(folder, r):
    a = r["agent"]

    def esc(v):
        return escape(str(v))

    links = "".join(
        f'<a href="{esc(k)}">{esc(k)}</a> '
        for k in sorted(r["output_sha256"])
        if k.endswith(".csv")
    )
    warnings = "".join("<li>" + esc(w) + "</li>" for w in a["warnings"])
    nav = "".join(
        f'<a class="tile" href="#{k}"><img src="{k}.png" alt="{k}"><span>View {k[3:]}</span></a>'
        for k in a["layers"]
    )
    links = "".join(f'<a href="#{k}">View {k[3:]}</a> ' for k in a["layers"]) + links
    summary = ""
    if r["action"] == "pattern" and r["layout"]["status"] == "candidate":
        m = r["layout"]
        x, y = m["center_mm"]
        summary = f'<p class="summary"><strong>Candidate pitch circle &nbsp; {m["pcd_mm"]:.3f} mm</strong> &nbsp; {m["station_count"]} centers at {m["pitch_deg"]:.2f}° · X {x:.3f} · Y {y:.3f} mm · Phase {m["phase_deg"]:.2f}°</p>'
    if r["action"] == "network" and a.get("ranked_forecasts"):
        summary = (
            "<h2>Expected variance reduction per second</h2><ol>"
            + "".join(
                f"<li>{esc(p['view'])} · {p['expected_gain_mm2_per_second']:.5g} mm²/s</li>"
                for p in a["ranked_forecasts"]
            )
            + "</ol>"
        )
    rows = []

    def coords(x):
        if isinstance(x, list):
            return ", ".join(coords(v) for v in x)
        return f"{x:.2f}" if isinstance(x, float) else str(x)

    for item in a["conditional_observations"]:
        vals = " · ".join(
            esc(k.removesuffix("_mm").replace("_", " "))
            + " "
            + esc(", ".join(f"{x:.3f}" for x in (v if isinstance(v, list) else [v])))
            for k, v in item.items()
            if k.endswith("_mm")
        )
        rows.append(
            f'<tr><td><a href="#{esc(item["layer"])}">{esc(item["id"])}</a></td><td>{vals}</td><td>{esc(coords(item.get("observed_ids", item.get("ids", item.get("endpoints_px", item.get("center_px", ""))))))}</td></tr>'
        )
    if r["action"] == "cadcheck":
        for item in r["comparisons"]:
            rows.append(
                f'<tr><td><a href="#{esc(item["layer"])}">{esc(item["id"])}</a></td><td>{esc(item["finding"])}</td><td>{esc(item["state"])}</td></tr>'
            )
    imgs = "".join(
        f'<section id="{k}"><h2>View {k[3:]} &nbsp; <a href="#top">↑ Overview</a></h2><a href="{k}.png"><img alt="{k}" loading="lazy" src="{k}.png"></a></section>'
        for k in a["layers"]
    )
    table = (
        "<div><table><tr><th>ID</th><th>Observation / mm</th><th>Pixels, IDs or state</th></tr>"
        + "".join(rows)
        + "</table></div>"
        if rows
        else "<p>No dimensions released to the agent. Overlays and logs can contain rejected or hypothetical numbers.</p>"
    )
    path = folder / "Review.html"
    path.write_text(
        f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Argoptes · {esc(a["action"])}</title><style>
body{{background:#f6f8f7;color:#133534;font:16px/1.55 system-ui;max-width:1040px;margin:auto;padding:24px}}
header{{padding:20px;background:#103a39;color:white}} h1{{margin:6px 0}} aside{{padding:14px 20px;background:#ffedd3}}
a{{color:#005f53}} div{{overflow:auto}} table{{width:100%;background:white;border-collapse:collapse}} th,td{{text-align:left;border-bottom:1px solid #cfdbdb;padding:10px}} img{{max-width:100%}} li{{overflow-wrap:anywhere}}
nav{{display:flex;gap:12px;overflow-x:auto;margin:16px 0}} .tile{{flex:1;min-width:135px;max-width:360px;text-decoration:none;background:#fff;padding:8px;border:1px solid #c6d8d2;border-radius:8px}} .tile img{{display:block;width:100%;height:145px;object-fit:contain;background:#eef2f1}} span{{display:block;font-weight:bold;padding:5px 0 0 4px}} .summary{{padding:14px;background:#daf3ea}} h1,td{{overflow-wrap:anywhere}} h1{{font-size:clamp(20px,4vw,32px)}}section h2 a{{font-size:14px}} tr:target, section:target h2{{background:#f9e5bd}} img{{height:auto}} @media(max-width:600px){{body{{padding:8px}}}}
</style><header id="top">ARGOPTES / {esc(a["action"])} / REVISION {folder.name[:8]}<h1>{esc(a["reason"].replace("_", " ").capitalize())}</h1>{esc(a["scope"].replace("_", " "))} · Review required · No automatic CAD edits</header>
<aside>{esc(a["next_action"])}</aside>{summary}<nav>{nav}</nav><ul>{warnings}</ul>{table}<p>Audit files &nbsp; <a href="evidence.json">evidence.json</a> {links}</p>
<p>Open a map for native pixels. Recheck the receipt after changing any input. No tolerance certification.</p>{imgs}</html>""",
        encoding="utf8",
    )
    return digest(path)
