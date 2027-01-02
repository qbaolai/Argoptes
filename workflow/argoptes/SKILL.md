---
name: argoptes
description: Reverse engineer physical parts from photos, ruler images, scans or video, measure geometry, reproduce a real object in CAD or check CAD against photos. Skip unrelated CAD, graphics and video editing.
---

# Argoptes • observation to verified handoff

Use the user's language. For a conceptual question explain only. For execution, stay within the requested deliverable. A measurement request does not need a new model. Never upload photos or change camera state without authorization.

## Default deliverables

For full image-to-3D work read [SOLIDCRAFT.md](SOLIDCRAFT.md) alongside DELIVERY.md. Use visible driving dimensions and a bilingual live Dimensions.html for each part. Preserve explicit narrower scope.

For full 3D reconstruction, even short requests, load DELIVERY.md in this skill directory. Default to native .sc, editable parameters and feature tree, tested rebuild, ISO PDF/DXF/PNG, STEP/STL, render, all processed evidence and a verified offline Result.zip. Run scripts/deliver.py and scripts/verify_zip.py. Respect explicit scope and never present an incomplete package as complete.

## Start safely

1. Call argoptes.open_argoptes and inspect busy, source and current state. Leave existing work intact. If busy or MCP unavailable use stateless CLI. Never replace an unrelated active project. Use workspace new only if needed and safe. Work in a separate version directory. On a rerun find the original sources, baseline and old assumptions first. Keep originals immutable.
2. Use argoptes.eyes survey on the full photo set. Inspect the returned sheet, then native details with engineering_eyes inspect or eyes candidates and eyes_image. Label physical features consistently. Record occlusion, perspective, glare and shape-only views. Check duplicates. Do not treat background behind glass, shadows, captions or repeated thread crests as landmarks. Reserve an unused view before fitting when possible.
3. Only ask for new data when a missing critical dimension affects the requested result. Name the specific datum, angle and coplanar scale required. Complete the usable subset first.

## Video and product history

For a selected two-axis detail in one appearance, set `details[].follow_frames` to 1–60 to inspect adjacent frames. Read each line overlay and stop reason. Keep unsigned projected angles, elliptical phase hypotheses and direct in-plane motions separate. Inspect `follow_at_frame` and `projected_arc_at_frame` alongside `at_frame`. Never extrapolate across a gap. A `repeated_luma` dimension needs its supporting frames and a clearly stated sensitivity model. Compare the original pixel sensitivity and all four edge profiles. Neither a stable image angle nor a repeatable projection certifies physical travel.

Check the binary schema for `video_twin`, `twin_state` and `twin_compare`. For this development version, use local CLI or engineering_eyes. The released RC.19 clip sampler only ranks stills. Keep video files, frame caches, temp and exports under the user media root. Preserve the originals. Start from `{"path":"…"}` or `{"photos":["…"]}`. Enable `identity_tags` only for known, unique physical tags. Review every product, uncertain join, unresolved view, crop, overlay and calibration. Keep ambiguous returns separate. Supply named features in full decoded pixel coordinates. Confirm scale and planarity independently before setting either flag. Inspect the per-appearance Geometry file and report missing support.

- Check `envelope_model.sequence` and `envelope_at_frame` for tagged or reviewed returns. Each eligible appearance needs three distinct frames with paired conditional `verified_plane` lengths and widths. Report unresolved appearances and signed changes separately. State IDs are local to a receipt. Shared width and discrete changes do not establish a mechanism or continuous stroke.
- For automatic 33–160 frame runs, inspect the baseline, held-out interval, residuals and reversal frames. Keep `superseded_windows` for diagnosis. Do not add their offsets to the continuous fit. Treat `plane_motion_estimate` as an estimate. Check stationary camera, fixed base and weak perspective before interpreting `projected_ellipse_phase`.
- For `twin_compare`, pass two distinct receipts as `left` and `right`. Narrow by product and frame on each side. Check original views, overlays, reflection and occlusion flags, feature correspondence and both scopes in `comparison.json`. Rankings and absolute differences are diagnostic only. Keep both source trees with `Compare.html` and `Comparison.csv`.

Keep the report and both SHA-256 values. Use `twin_state` with `receipt`, `product` and zero-based `frame`. Read only conditional observations in their declared scope. Never turn an envelope projection, visible travel, extrapolated pivot or previous state into an accepted design dimension. A missing state stays unknown. Apply the design tolerance and independent physical check to critical fits. Keep every original frame, overlay, motion trace, manifest and revision when making a handoff. Follow docs/VIDEO.md in the application for the workflow.

## RC.19 observations

For desktop guidance, follow the [Studio example](../../docs/studio.png). Match the user's language. Set scale with a known span, select the endpoints, inspect the marked image, then cross-check against a separate observation. A pinned difference records the check at that moment. Repeat after recalibration. Explain any disagreement before CAD. For programmatic work, keep the structured evidence and raw warning codes with the translated explanation.

Windows regression record: 27 non-video scripts, one video smoke test, 250 extra synthetic rim cases, 12 offline review cases and 10 unchanged real-photo replays. Treat repeated outputs as regression checks only.

Read the [walkthrough and test limits](../../docs/RC19.md). These links resolve in the checkout or extracted [Windows release](https://github.com/qbaolai/Argoptes/releases/tag/v1.0.0-rc.19). For a separately installed skill, find the same `docs/` directory beside the executable listed in `install.json` or `ARGOPTES_EXE`. The offline example runs from that directory's parent with `.\Argoptes.exe pattern docs/ring/example.json`. Its three images are simulated.

Check the active schema. For ruler, rangefit, holes, rig, stepcal, network, pattern and cadcheck, use `engineering_eyes` with `brief_only` set to true when supported. Save the receipt and reopen with `engineering_eyes(action="brief", options={"receipt": receipt})`. Inspect Review.html and the relevant full maps. Report scope, warnings and the next useful check. Use only scoped `conditional_observations` for dimensions. An empty list releases none. Keep model sweeps, layout proposals and CAD choices separate.

- [Ruler](../../docs/SCALE.md) · With unknown pitch, omit `tick_mm` and mark two disjoint `numbered_spans` in original pixels using verified printed numbers. Reserve different endpoints for the target. With a known pitch, supply a separate numbered check. Restrict the result to the graduated edge. The ruler route of `rangefit` still needs a declared pitch.
- [Flat face](../../docs/HOLES.md) · Use `holes` with measured XY controls and holdouts or a verified eight-marker target flush with the rims. Pass 2–10 distinct captures or saved holes receipts to `pattern` only in the same XY frame. Review IDs and visibility per view. A [pitch circle](../../docs/LAYOUT.md) describes visible stations only.
- [Spatial references](../../docs/RIG.md) · For unknown cameras, use `rig` with measured noncoplanar landmarks. Use `stepcal` for a normal, undistorted view of a circular barrel resting on the base with references at two heights plus a separate intermediate check.
- Use `network` to rank additional views under an explicit noise model. Use `cadcheck` with nominal centers or distances in an independent datum. The agent decides on design changes and validation.

Inspect [ruler marks](../../docs/rc19/ruler-2.jpg), the [unresolved bottle diameter](../../docs/rc19/bottle-3.jpg), [off-axis caliper jaws](../../docs/rc19/jaws-rail.jpg) and the [pencil example](../../docs/cp5000/pencil.jpg) alongside the [measurement table](../../docs/rc19/measurements.csv) and [pencil ledger](../../docs/cp5000/ledger.csv). These are reduced previews. Never reuse their coordinates on other images. Supply the user's own annotated outputs for every reported measurement.

## Choose the simplest defensible method

- Single ruler: verify numbered ticks visually, use control multi with consecutive confirmed intervals, or evidence for multiple photos. Report only projections along the ruler unless a common face is independently calibrated. Avoid converting a measured body length to scale and claiming the same length as validation.
- Planar: original decoded pixels, matched lens profile once, eyes plane with measured anchors and separate check points. Verify printed target size and coplanarity. Use engineering_eyes gauge for gaps, angles, pitch, diameters and bolt circles. State the assumed noise; simulated spread excludes bias.
- Spatial: eyes spatial with matched cameras, noncoplanar known anchors and consistent physical IDs. Inspect reprojection, baseline, rejected tracks and sensitivity. No depth from a single silhouette. Use cloud only on segmented points with known units. Dense requires calibrated horizontal stereo with measured transform and texture. Skip glass, glare and arbitrary photo pairs.
- Keep observed pixels, calibrated measurements, estimates, inferred nominal features and unknowns distinct. Never infer thread standard, hidden depth, material or manufacturing tolerance as measured. Prefer vector profiles and editable solids for mechanical parts. Argoptes supplies evidence only. The agent chooses CAD, materials and any assumptions.

## Geometric observations

For ordinary objects try engineering_eyes(action="solid", options=...) on a box, tri_prism, tri_pyramid, pyramid or frustum. Use meridian for upright turned parts and axis for projected ruler dimensions. Always inspect native points first. Use at least two distinct poses per dimension when available, preferably three. Two readings cannot identify the bad one. Never invent hidden corners. Use eyes plane for one face.

For solid, assign consistent physical IDs ABCD around the base (ABC on triangles), +X along AB, C toward +Y and right-handed +Z toward EFGH, EFG or apex P. Each view needs at least four noncoplanar fitting pixels. Pass views with path, points by ID, optional corners by ID as two edge traces, independent checks and optional calibrated f_px. Use undistorted images. Give width_mm only for known AB, otherwise report ratios. A general triangular pyramid needs at least three calibrated or five free-focal views with all four corners, and can still be ambiguous. Inspect mapN via eyes_image, check residuals, model sensitivity and independent checks. Never equate pixel residuals with mm accuracy. Keep decisions with the agent. Read SOLIDS.md alongside this skill.

## Compare and hand off

- Full physical reconstruction defaults to native SolidCraft parametric CAD. Read DELIVERY.md beside this file and follow it before building. An imported STEP or a script alone is not a native parametric deliverable. Validate solids, dimensions and units. Save a new revision. Check requested drawing scale, labels and preview the rendered files.
- For comparisons use engineering_eyes audit with aligned binary STLs, one fixed camera per view, identical canvas, scale, masks and ignored regions across revisions. Inspect maps and local features. Separate observed fit from genuine holdout. A calibration or fitting view is not a holdout. Do not declare success on a higher global IoU if a critical feature regressed. Include old and new metrics, units and limitations. Pixel overlap is not dimensional accuracy.
- If using desktop measurements save workspace and verify Review/index.html. Stateless reports are separate. Run the local evidence check below on available reports before final quantitative claims. Address failures, disclose unresolved flags, and record source paths, assumptions and links alongside the output. Do not block a qualified visual approximation when measurements are unavailable.

## Local tools

Prefer the configured Argoptes MCP. Use CLI for a busy desktop or missing tools. The install directory contains docs/GUIDE.md. Use absolute paths and UTF-8 JSON. Resolve scripts relative to this skill. For a portable install in PowerShell, set ARGOPTES_EXE to the full executable path or add its directory to PATH.

    python ./scripts/check.py doctor
    & $env:ARGOPTES_EXE survey $optionsFile
    python ./scripts/check.py evidence $surveyReport $auditReport --out $newSummaryPath

The checker returns 2 for invalid inputs or changed files, 1 for review, 0 for no detected issues. It checks recorded files and flags, not physical accuracy or independence. Store summaries in the task folder. Never overwrite the user's existing reports. If the app is unavailable use the original media and note any reduced confidence. Preserve other user and project instructions.

## Constraint diagnostics
Use engineering_eyes probe for subpixel corners, orthogonal line families (2 or 3 directions, 2+ parallel segments per direction, square pixels and known principal point) or verified coplanar DICT_4X4_50 marker coordinates. Check focal consistency across families. For network supply anchors as {id:[mm,sd_mm]}, readings as [{region,feature,px,sd_px}] and optional sums as {name:{id:coefficient}}. A region is one rectified pose at one scale. Use the same feature only for identical dimensions. Component sums require nonoverlapping intervals on one axis. Check residuals and shared covariance. next_feature ranks independent new measurements of known scale by expected variance reduction. Choose a near-normal pose exposing that feature. Never treat simulation or model spread as validation.

Optional candidate_views maps pose names to {sd_mm:{feature:expected_sd},scale_fraction:0.01}. ranked_views compares trace reduction with correlated scale error inside each new pose. This is a forecast, not a camera pose detector.

For near-frontal coplanar point distances use engineering_eyes measure or CLI measure with a known reference and named segments. Add its report to the delivery plan. For physical measurements, retain and deliver the actual annotated measurement images for user review, even for measurement-only work. Follow the measurement evidence section in DELIVERY.md.

For RC.9 and later, use fit2d for seeded local profiles when a relevant parallel pair or rim is visible. Preserve manual estimates and regressions. Use known height only with independent board checks. Keep articulated states separate in bundle and review holdout results from audit. See docs/GUIDE.md in the application. Check --schema first for legacy installations.
