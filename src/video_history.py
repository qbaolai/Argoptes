"""Verify immutable capture trees and query a time-indexed observation, never a live state."""

import json
import re

import video_frames as vf
from video_source import media_file


def read(p):
    return json.loads(p.read_text("utf8"))


def needs_review(appearance):
    return appearance.get("identity") == "tag_collision" or bool(
        appearance.get("joins") and appearance.get("identity") != "reviewed"
    )


def receipt(token, originals=True):
    report = media_file(token["report"])
    root = report.parent
    if report.name != "evidence.json" or vf.sha(report) != token["sha256"]:
        raise ValueError("Invalid capture receipt")
    manifest = media_file(root / "manifest.json")
    if token.get("manifest_sha256") and vf.sha(manifest) != token["manifest_sha256"]:
        raise ValueError("Manifest changed")
    files = read(manifest)
    if files.get("evidence.json") != token["sha256"]:
        raise ValueError("Receipt mismatch")
    r = read(report)
    if r.get("schema") != "argoptes.video/1":
        raise ValueError("Unknown capture schema")
    if originals:
        for path, digest in r["metadata"]["sources"].items():
            if vf.sha(media_file(path)) != digest:
                raise ValueError("Original evidence changed")
    required = {"Review.html", "evidence.json", "survey.jpg", "tracks.json"}
    required.update(v["thumbnail"] for v in r.get("unresolved_views", []))
    for detail in r.get("details", []):
        required.update([detail["original"], detail["overlay"], detail["evidence"]])
        required.update(
            s["overlay"] for s in detail.get("follow", {}).get("samples", [])
        )
    for item in r["products"]:
        required.add(item["digital_twin"])
        for a in item["appearances"]:
            required.update([a["geometry"], a["motion"]])
            if a["clip"]:
                required.add(a["clip"])
            for v in a["views"]:
                required.update([v["overlay"], v["original"]])
    if not required.issubset(files):
        raise ValueError("Incomplete evidence inventory")
    for name, digest in files.items():
        path = media_file(root / name)
        if not path.is_relative_to(root) or vf.sha(path) != digest:
            raise ValueError("Changed capture artifact " + name)
    return root, r


def lineage(token, product_id):
    """Attach a newly captured observation to an explicitly identified physical item."""
    if not token:
        return []
    root, prior = receipt(token)
    previous = token["product"]
    if not re.fullmatch(r"Product_[0-9]{3,6}", previous):
        raise ValueError("Invalid item")
    old = next((x for x in prior["products"] if x["id"] == previous), None)
    if (
        not old
        or token.get("same_item_verified") is not True
        or any(needs_review(a) for a in old["appearances"])
    ):
        raise ValueError("Confirm the same physical item before linking observations")
    earlier = read(root / old["digital_twin"])
    records = list(earlier["history"])
    records.append(
        {
            "report": str(root / "evidence.json"),
            "sha256": token["sha256"],
            "item": previous,
            "sequence": earlier["sequence"],
            "capture": earlier["capture"],
            "at": earlier.get("captured_at"),
            "linked_to": product_id,
        }
    )
    return records


def state(options):
    root, r = receipt(options["receipt"], options.get("check_originals", True))
    wanted = options.get("product")
    target = options.get("frame")
    if target is not None and (type(target) != int or not 0 <= target < r["frames"]):
        raise ValueError("Frame outside source")
    items = []
    for product in r["products"]:
        if wanted and product["id"] != wanted:
            continue
        twin = read(root / product["digital_twin"])
        envelopes = twin.get("envelope_model")
        if envelopes is None:
            from video_states import aggregate

            envelopes = aggregate(product["appearances"])
        row = {
            "id": product["id"],
            "sequence": twin["sequence"],
            "history": twin["history"],
            "current_state": None,
            "envelope_model": envelopes,
            "envelope_at_frame": next(
                (
                    s
                    for s in envelopes["sequence"]
                    if target in s["frames"] and s["state"]
                ),
                None,
            ),
            "at_frame": None,
            "latest_prior": None,
            "projected_arc_at_frame": None,
            "projected_arc_latest_prior": None,
            "conditional_observations": [],
            "unknown": twin["unknown"],
            "identity_review": False,
            "follow_at_frame": [
                dict(
                    sample,
                    scope="image_only",
                    conditional=False,
                    evidence=q["evidence"],
                    anchor_frame=q["frame"],
                )
                for q in twin.get("details", [])
                for sample in q.get("follow", {}).get("samples", [])
                if target is not None
                and sample["frame"] == target
                and any(
                    a["id"] == q.get("appearance") and not needs_review(a)
                    for a in product["appearances"]
                )
            ],
            "operator_regions": [
                q
                for q in twin.get("details", [])
                if target is None or q["frame"] == target
            ],
        }
        for a in product["appearances"]:
            if needs_review(a):
                row["identity_review"] = True
                continue
            row["conditional_observations"].extend(
                m
                for m in a["conditional_observations"]
                if target is None or m["frame"] == target
            )
            motion = read(root / a["motion"])
            for window in motion["windows"] + motion.get("projected_arcs", []):
                prefix = (
                    "projected_arc_"
                    if any(
                        c.get("model") == "projected_ellipse_phase"
                        for c in window["constraints"]
                    )
                    else ""
                )
                for s in window["states"]:
                    if (
                        not s["observed"]
                        or s.get("value") is None
                        or not window["constraints"]
                    ):
                        continue
                    evidence = {
                        "appearance": a["id"],
                        "frame": s["frame"],
                        "time_s": s["time_s"],
                        "value": s["value"],
                        "reference_frame": window["first"],
                        "hypothesis": window["constraints"][0],
                        "scope": window["scope"],
                        "path": a["motion"],
                    }
                    if target == s["frame"]:
                        row[prefix + "at_frame"] = evidence
                    elif target is None or s["frame"] < target:
                        prior = row[prefix + "latest_prior"]
                        if not prior or s["frame"] > prior["frame"]:
                            row[prefix + "latest_prior"] = evidence
        items.append(row)
    if wanted and not items:
        raise ValueError("Unknown product")
    return {
        "version": r["version"],
        "products": items,
        "cad_write": False,
        "review": str(root / "Review.html"),
        "warning": "Never carry a past state across a missing or occluded interval.",
    }
