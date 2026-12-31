# Operator and agent guide

[Tiếng Việt](VI.md) · [Connect an AI](#connect-a-client) · [Agent workflow](#agent-session) · [CLI](#cli-reference)

## First run

Open PowerShell **inside the extracted Argoptes folder**. No camera, model or AI account needed.

![Demo plate with a scale](plate.png)

~~~powershell
.\Argoptes.exe --version
$sample = (Resolve-Path .\docs\plate.png).Path
$view = @{path=$sample; visible=@('middle')}
@{views=@($view); targets=@('middle')} | ConvertTo-Json -Depth 8 | Set-Content survey.json -Encoding utf8
$result = .\Argoptes.exe survey survey.json | ConvertFrom-Json
Invoke-Item $result.sheet
$region = @{id='middle'; roi=@(@(325,128),@(495,298)); mode='edge'}
@{views=@(@{path=$sample; regions=@($region)})} | ConvertTo-Json -Depth 8 | Set-Content inspect.json -Encoding utf8
$detail = .\Argoptes.exe inspect inspect.json | ConvertFrom-Json
Invoke-Item $detail.sheet
$detail.report
~~~

![First tile of the actual inspection sheet](edge.png)

Look at the first tile. The white ring shows the detected edge. The coordinates in the code select the middle opening in this particular image. Change them for your own image. The report links the result back to the input.

**Check by hand.** The two end ticks span 320 pixels. The opening spans about 98 pixels. 98 × 50 / 320 gives 15.31 mm. Inspect finds edges. This calculation supplies the scale. A single view cannot confirm depth.

## Photograph your own part

![Studio controls](studio.png)

1. Use **Add images** to load a copy of your photos. Keep the ruler flush with the face of interest and shoot square to it. A ruler on the table will give the wrong scale for a raised face.
2. Zoom in and check both endpoints. Use **Calibration** to set a known distance, then **Length** to select the endpoints of a feature on that plane.
3. Check another known length before exporting. If it disagrees, check units, focus and perspective. For the next face, take another photo and calibrate again.
4. Ask your agent to give you a table with feature, source image, reference, estimate, independent check and missing views. Give it the path to a local folder it can read.


## Connect a client

Place the extracted folder at its final location. For Codex use the setup script in the README or add this block to ~/.codex/config.toml with your actual path.

```toml
[mcp_servers.argoptes]
command = 'D:\Tools\Argoptes\Argoptes.exe'
args = ["--mcp"]
```

Copy workflow/argoptes to ~/.agents/skills/argoptes. Set ARGOPTES_EXE to the full executable path if copying manually. Restart the host. For any stdio MCP client use the executable as command and one argument `--mcp`. For clients without skill discovery, include the contents of SKILL.md and a path to DELIVERY.md in agent instructions. Keep this folder accessible. This distribution also includes AGENTS.md.

Migration from Reality2CAD requires backing up the old integration first. Retire its server block, related tool overrides and old skill outside active discovery before registering Argoptes. Update explicit project references to argoptes.open_argoptes and the new skill. Preserve data separately. To uninstall remove the Argoptes block and its installed skill. Existing projects stay in the data folder.

Run `python workflow/argoptes/scripts/check.py doctor` from the extraction root. This starts a fresh stdio process, checks eleven tool names and runs CLI help. It cannot confirm that your host has reloaded its configuration. In a new agent session ask it to list Argoptes tools and run a survey on assets/argoptes.png. No camera is required.

## Agent session

1. Read the [skill](../workflow/argoptes/SKILL.md). Call open_argoptes then control with action status. Preserve any open work. Use CLI for unattended sessions.
2. Start with eyes, action survey, options like the example below. Open eyes_image with report and layer sheet. Use engineering_eyes inspect with matching feature IDs, then inspect map1, map2 and subsequent maps. Save **each** returned report path, including failures that produced reports.
3. Use the simplest valid calibration. All points refer to original decoded pixels with origin at upper left. Verify tick values and planes independently. Never infer depth from apparent size.
4. Keep an unfit view aside. Use audit to compare STL revisions in the same camera frame. Report local regressions even when global overlap improves.
5. For a complete reconstruction read [delivery](../workflow/argoptes/DELIVERY.md) before modeling. Keep all evidence folders intact until archive verification.

```json
{"views":[{"path":"D:/Parts/front.png","visible":["rim"]}],"targets":["rim","bottom"]}
```

## CLI reference

Use `Argoptes.exe ACTION options.json` or pipe UTF-8 JSON to `Argoptes.exe ACTION -`. Pass only the options object. Read stdout as JSON and check the exit code. Invalid analysis returns code 1 with error JSON on stderr. Run `--schema` for action descriptions. Report files contain input and result. Example for inspect:

```json
{"views":[{"path":"D:/Parts/front.png","regions":[{"id":"rim","roi":[[20,30],[310,260]],"mode":"edge"}]}]}
```

| Action | Use |
| --- | --- |
| survey | Contact sheet, quality, duplicates, missing targets |
| inspect | Native crops, channels, edges and coverage |
| candidates | Proposed lines and ellipse samples for review |
| target | Printable board. Measure both printed scales |
| plane | Four or more [u,v,Xmm,Ymm] anchors plus separate checks |
| spatial | Matched cameras and six or more noncoplanar anchors per view |
| gauge | Measurements and simulated spread from a plane report |
| cloud | Fit segmented points. Confirm units independently |
| dense | Calibrated horizontal stereo on textured surfaces |
| audit | Fixed-pose revision comparisons with binary STL files |

Studio groups file and camera actions under Source, fits under Geometry and distance tools under Measure. Calibrate at right before measuring. Ctrl+O opens a file, Ctrl+S saves, Ctrl+R opens the offline review. Shift-click to pin a note. Studio review and stateless reports are separate. Use Review → Open all project folders to locate both. Only start a camera with permission.

## Optional CAD handoff

Install Python 3.11 dependencies in a separate environment with `python -m pip install -r workflow/argoptes/requirements.txt`. Point SOLIDCRAFT_CLI at your trusted SolidCraft CLI executable. Keep plans outside Result. The checker uses OpenCV for survey hashes. Exit 1 indicates review, 2 invalid input, 0 no detected flags. The delivery scripts expect a compatible SolidCraft document and CLI, envelope-changing edit, selectable PDF text and the exact folder layout in DELIVERY.md. They verify existing work. The agent creates the CAD and drawings. Do not share source photos or local file paths publicly without review.

## Geometric constraints

For sparse polyhedral measurements see [SOLIDS](SOLIDS.md). For turned profiles see [MERIDIAN](MERIDIAN.md). Both actions use engineering_eyes or the stateless CLI in the source version. Use the installed server schema to verify availability before calling an older packaged build.

## Constraint diagnostics
Use engineering_eyes probe for subpixel corners, orthogonal line families (2 or 3 directions, 2+ parallel segments per direction, square pixels and known principal point) or verified coplanar DICT_4X4_50 marker coordinates. Check focal consistency across families. For network supply anchors as {id:[mm,sd_mm]}, readings as [{region,feature,px,sd_px}] and optional sums as {name:{id:coefficient}}. A region is one rectified pose at one scale. Use the same feature only for identical dimensions. Component sums require nonoverlapping intervals on one axis. Check residuals and shared covariance. next_feature ranks independent new measurements of known scale by expected variance reduction. Choose a near-normal pose exposing that feature. Never treat simulation or model spread as validation.

Optional candidate_views maps pose names to {sd_mm:{feature:expected_sd},scale_fraction:0.01}. ranked_views compares trace reduction with correlated scale error inside each new pose. This is a forecast, not a camera pose detector.

## Video observations (source preview)

Run from the checkout in PowerShell with a local video under the media root.

    $env:ARGOPTES_MEDIA = 'D:\Media'
    .\tools\video.ps1 -Path 'D:\Media\capture.mov' -Limit 12 -Hz 4

Source MCP engineering_eyes action video accepts path, limit (1..40), hz (0..30 exclusive of zero), optional normalized roi [left,top,right,bottom] for ranking only. Use eyes_image with sheet. Read result.views in evidence.json for zero-based decoded frame IDs, approximate seconds, PNG paths and DICT_4X4_50 corners in decoded pixels. Send selected paths to inspect or probe. Cached runs validate output hashes. Set ARGOPTES_MEDIA before launching the client. The default is Videos under your home directory. Reports go into its Argoptes subfolder.

One sharp candidate per equal frame-count interval, then near-duplicate rejection. Requires FFmpeg-readable video with frame count and FPS. Check incomplete, motion blur, variable frame rate and hand occlusion. No object tracking yet. A stationary tag tracks the scene when the object moves. A moved ruler provides only local evidence. Do not transfer scale, calibration or poses without verification. Use separate rigid groups and independent checks before CAD.

## Measure

Run `Argoptes.exe measure pair.json` or call `engineering_eyes` with action `measure` and the same options. Replace the illustrative coordinates and path with your own. Use one front-facing image per run, with the reference and measured edge on the same plane.

```json
{"views":[{"path":"D:/samples/part.jpg"}],
 "reference":{"a":[20,40],"b":[420,40],"mm":100},
 "segments":[{"id":"Width","a":[55,80],"b":[175,80],"cad_mm":30}]}
```

Coordinates start at the top left of the decoded image, x right and y down. Supply 1–24 named pairs. Use short unique IDs starting with a letter (ASCII letters, digits, underscore and hyphen). The optional CAD value gives a signed difference. Gold marks the reference, cyan the measured pair. Distance in mm equals pixel distance times reference mm divided by reference pixels. No perspective correction or independent uncertainty estimate is applied.

Open map1.png through mapN.png beside evidence.json or request layer map1 through mapN with eyes_image. The sheet previews the first pair. points.csv contains source coordinates and results. Add the measure report to the delivery plan alongside survey, inspect and audit. The checker verifies saved hashes and returns review for single-scale estimates. Keep the original image and review every point before accepting a dimension.

## RC.6–RC.9 validation candidate

### Subpixel edge fitting

Run `Argoptes.exe fit2d fit.json` or pass these options to MCP engineering_eyes with action fit2d. Supply decoded pixel coordinates for your image.

```json
{"views":[{"path":"D:/photos/part.png"}],
 "reference":{"a":[10,10],"b":[210,10],"mm":100},
 "point_sd_px":0.5, "scale_sd_fraction":0.002,
 "features":[{"id":"Width","kind":"gap","a":[80,100],"b":[220,100],"span_px":32,"search_px":5,"cad_mm":70},
             {"id":"Hole","kind":"circle","a":[103,250],"b":[197,250]},
             {"id":"Rim","kind":"ellipse","a":[93,370],"b":[207,370],"minor_px":64}]}
```

For parallel edges, seed a perpendicular segment. For a circle or ellipse, mark opposite ends of a diameter or the major axis. minor_px is the full minor axis length. Use search radii from 2 to 32 px. Inspect mapN, points.csv and residuals.csv before accepting results. The first map is the sheet. Cyan shows measured endpoints, blue the fitted curve and red rejected samples. Bright glare or a second stronger edge inside a search strip can bias results. The ellipse output is the mapped image major chord, not a recovered physical maximum diameter.

Conditional SD uses the larger of the assumed point SD (default 0.5 px) and retained fit RMS, plus scale uncertainty (default zero fractional uncertainty) and reference endpoint noise for simple scaling. It excludes lens, pose, height and systematic errors. Do not infer accuracy from displayed digits.

### Known height

Replace reference with top-level anchors and checks, each row [u,v,X_mm,Y_mm]. Provide at least six spread board points and two separate checks. Set views[0].camera to a lens JSON containing size [width,height], K and distortion. Set height_mm on each feature, positive from the board towards the camera. Default limit_px is 1.5. Orange crosses mark controls and purple crosses mark checks. The working surface must be parallel to the board. Fitting is in image space, so strongly converging edges require rectification first. Board flatness and print size require external checks.

### Rigid refinement

Run bundle with the spatial inputs described by --schema. Use 2–10 distinct calibrated views with noncoplanar pose anchors, separate checks, shared point IDs, the same nonempty state string and optional per-view sd_px (default 1). Fixed intrinsics, robust joint pose and point adjustment, at most 60 accepted tracks. Compare baseline with candidate_dimensions and inspect each mapN. Never merge moving parts across states. A matching label alone cannot establish rigidity. A review result must be investigated before use.

### CAD revision review

Run audit with consecutive STL versions in the same coordinate frame and optional positive max_p95_px in canvas pixels. The report records signed landmark offsets (CAD minus observed), excess and missing area in canvas pixels squared, and changes from the first revision. Among revisions without fitting-view regressions, review.selected_revision minimizes average fitting-view contour error. Holdouts cannot change the choice. Use an independently established pose and reserve the holdout until the choice is frozen. Reusing a holdout for tuning invalidates it. Missing holdouts, missing limits, excess P95 or holdout regression require review. A pass covers supplied projections only. CAD edits, interference checks and physical validation remain separate.

### Validation limits

On 24 deterministic noisy simulated widths, mean absolute error went from 0.868 mm for the seed coordinates to 0.034 mm after fitting (P95 0.109 mm). The tilted lens tests exercise exact projected points, not real camera calibration. On the single RC.5 jaw example with the same 427 px board scale, the display read 24.03 mm, the manual estimate was 23.83 mm and the fitted estimate was 23.77 mm. The increased discrepancy blocks promotion to stable. Do not extrapolate these results to other objects.
