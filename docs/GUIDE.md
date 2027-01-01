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
2. Under **Set scale**, enter the distance in millimetres. From 2 cm to 5 cm enter 30. For equally spaced ticks enter the distance per interval. For a rectangle, enter both sides and trace its corners in order, starting along side 1. Accept automatic yellow marks only if printed numbers confirm a 10 mm step.
3. Choose **Length**. Scroll to zoom at the pointer. Click both endpoints, or press **Esc** to cancel the current picks. Check the resulting line and any warnings. On a narrow screen the three-line button opens the image list.
4. Check another known length before exporting. For a length without a warning, **Compare with a known value** can add the current difference as a pin. Pins stay fixed when measurements change. Remove stale pins via **Review**. If it disagrees, check units, focus and perspective. For the next face, take another photo and calibrate again.
5. Use **Export marked image + JSON** for this view or **Review** for the full project. Inspect paths, originals and notes before sharing. Ask your agent to give you a table with feature, source image, reference, estimate, independent check and missing views. Give it the path to a local folder it can read.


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

### Multiple references (source preview)

For fit2d, replace reference with references (2–64 objects with a, b, mm on the same plane). Pick corresponding points on the tick strokes at the same vertical position. Two scales must agree within 1.5%. With more, a majority must agree with the median within 1.5%. The scale uses squared pixel length weights. Inspect accepted and scales in calibration. This checks consistency, not shared bias, perspective or print accuracy.

Alternatively set "charuco":{} to detect a 7 by 10 DICT_4X4_50 board with 24 mm squares and 16 mm markers. Override size, square_mm, marker_mm and legacy for other layouts. The planar fit needs 12+ corners. One in four sorted IDs is withheld. Orange lines join measured inliers, magenta crosses identify checks. Default worst held-out error limit is 3 px. Failed fits stop by default. Explicit diagnostic:true inside charuco allows inspection of failed check residuals, marking rows failed. Do not use them for dimensions. Both modes assume a flush target. For raised features use a lens profile, measured height and checked anchors. Do not pool paper and tool scales.

## Cylinder on a support plane

Use action `cylinder` for a circular barrel lying on its straight side. This is distinct from the existing cloud cylinder fit and the axial meridian profile. The method estimates the radius from tangent planes and contact. No CAD dimension is used as a prior.

### Geometry

Work with world support Z = 0. Let C be the calibrated camera centre, H = |Cz| and u the unit normal from the support towards C. Undistort sampled pixel coordinates and rotate the resulting rays into world coordinates. Fit each family of side rays to a plane through C. Inward unit normals n1 and n2 determine the cylinder direction by their cross product. Project that direction onto the support to get a unit axis a and refit both planes subject to n·a = 0. Let b = normalize(u × a).

The nearest point of the axis relative to the camera is O = d b + (r − H) u, since the cylinder centre is one radius above its support. Tangency requires n·O = r. Solve the two linear equations for signed displacement d and radius r.

    [ n1·b   n1·u − 1 ] [ d ]     [ H n1·u ]
    [ n2·b   n2·u − 1 ] [ r ]  =  [ H n2·u ]

For an optional circular end rim of independently known radius rho, a support line on its projection defines an inward plane normal m. At station s along a, m·(O+s a) = rho sqrt(1−(m·a)^2). The absolute difference between stations gives axial length. A point on the axis uses rho = 0. A rounded cap silhouette does not necessarily locate that point. A wrong end model biases length.

For a centred, front-facing barrel, let q be its apparent half-width mapped onto the support. Then tan(alpha) = q/H and sin(alpha) = r/(H−r). Hence diameter = 2q/(sqrt(1+(q/H)^2)+q/H). Camera height remains necessary even with arbitrarily many ticks on one ruler if focal length is unknown. Different H and focal lengths can give identical pixels.

### Inputs and review

Supply one view with path and camera as in fit2d, plus anchors and checks on the actual support plane. Supply supported=true only for a straight wall in contact with that support. The two sides arrays each contain 3–512 ordered decoded pixel pairs sampled along straight silhouette edges. Prefer 10 or more spread samples. Optional ends contains two objects, each with line (two points defining a projected end tangent in undistorted geometry, supplied as corresponding raw pixels) and radius_mm. No thread, shoulder or base radius is inferred. The side_limit_px default is 2 undistorted pixels. A deterministic least-median fit needs 70% consensus per side. Inspect red rejected samples, individual errors, tilt and residuals. A good fit cannot prove support contact. A protruding cap, an elliptical or tapered wall, a compressible support and a wrong scale can all invalidate the answer.

For sensitivity only, omit camera, anchors and checks. Provide sensitivity.references as multiple known ruler segments, camera_heights_mm as an increasing array and ruler_height_mm above the support. These hypotheses assume a perpendicular camera with centred principal point, square pixels and zero distortion. Each focal length equals observed px/mm times the difference of heights. Use these scenarios to explain ambiguity. Never select a height by matching a desired CAD result. Always retain the review status.

See tests/verify_cylinder.py for executable inputs and independent projection tests. The synthetic noise test assumes exact intrinsics and pose. Results cannot certify real camera accuracy.

### References

- [Criminisi, Reid and Zisserman, Single View Metrology](https://pages.cs.wisc.edu/~dyer/ai-qual/criminisi-iccv99.pdf) for reference planes and geometric ambiguity.
- [Zhang, Flexible Camera Calibration by Viewing a Plane from Unknown Orientations](https://robots.stanford.edu/cs223b04/JeanYvesCalib/papers/zhan99.pdf) for calibrated planar targets.
- [IEEE Transactions on Robotics, 2005, cylinder projection geometry](https://www-sop.inria.fr/members/Philippe.Martinet/publis/2005/tro05pierre.pdf) for the two silhouette planes. The contact solve and test protocol above are specific to Argoptes.

## P1 camera distance and contact geometry (experimental)

Both actions return review evidence in the original pixel coordinates. Use the
CLI schema or eyes tool. Distance means the perpendicular distance in mm from
the optical center to the support. A null estimate means the fit was withheld.
The maps contain measurements or diagnostics. Orange denotes calibration
segments, cyan denotes object samples and red marks rejected samples in
rangefit or predicted positions in selfcal. Green circles mark held-out controls.
Input observations and original source hashes are retained in evidence.json.

### selfcal

Set shared_camera=true and supply 1–16 views of the same resolution, orientation,
lens and crop. Use multiple different tilts. Square pixels and a centered
principal point are assumed. Set radial=true to estimate one shared radial
coefficient k1 with adequate frame coverage. Keep object, reference and landmarks
rigidly fixed relative to each other. World Z=0 is the support, negative Z
extends toward the camera. Set reference_height_mm to the elevation of the
marked surface above the support (default zero).

Each view has path and one of these references.

* charuco={} uses C01 by default. Every fourth detected corner in ID order
  starting with the second is reserved for checks.
* stations contains at least four [u1,v1,u2,v2,station_mm] rows at matching
  positions along the two edges of a ruler of known width_mm. The edges are
  Y=0 and Y=width_mm. Use long spans. Every fourth station starting with
  the second is reserved after sorting.
* anchors has six or more [u,v,X_mm,Y_mm] rows. checks has at least two
  independent rows in the same format. Distribute controls across both axes.

Optional shape has kind, origin_mm=[x,y], dimensions_mm and optional yaw_rad.
These are initial guesses for a shared nonlinear fit. Each view supplies object
as a list of pixel pairs. The input order depends on the shape.

* box [L,W,H] uses four base corners in local order (0,0), (L,0), (L,W),
  (0,W) then matching top corners. Origin is the first base corner.
* sphere [R] uses at least six distributed silhouette points.
* cone [R,H] uses the apex then at least five base rim samples. Axis is vertical.
* barrel [R] uses six or more samples on both straight cylinder silhouettes.
  Origin is a point on the projected axis in support coordinates. The returned
  axis origin is the nearest point on that line to the world origin.

Optional landmarks maps IDs to initial XYZ in mm. Each must appear in points
as ID to pixel in at least two views. Each constraints entry has kind, four
ids [a,b,c,d] and positive sigma. parallel uses the cross product of normalized
AB and CD, perpendicular their dot product (dimensionless sigma). concentric
matches midpoints of diameters AB and CD. symmetry reflects A onto B through
the plane at C normal to CD (sigma in mm for the latter two).

For centered normalized homography columns a,b, solve orthogonality and equal
norm of inverse-intrinsic transformed columns for squared focal length.
Initialize poses by PnP. Jointly minimize robust projection, tangency and
constraint residuals. Check pixels never enter the objective. Reject maximum
check error above 3 px, RMS above 2 px, unstable fits and poorly observed
parameters. The local log-focal sensitivity projects the focal Jacobian column
off the nuisance columns using a one-pixel noise floor. It cannot account for
unmodeled lens distortion, print scale, warped paper or incorrect geometry.

### rangefit

For a supported circular barrel photographed nearly straight down, set
supported=true and frontoparallel=true. Confirm shared_lens_and_barrel=true
for multiple views. Each view needs path, ruler_height_mm, references
(two or more {a,b,mm} segments on the ruler), sides (two arrays of 3–512
silhouette pixels each), and optional ends as in cylinder. Use a substantially
different magnification for each view without zooming or changing crop.
The ruler and object may move between shots. Manually supplied correspondences
are required except for automatic ChArUco controls in selfcal.

The ruler gives scale s in px/mm. For focal length f in pixels and marking
elevation h, support distance H=f/s+h. For each of 81 logarithmic focal samples
the solver intersects silhouette tangent planes with the contact constraint.
profile.csv records diameter, distance and optional end length per view.
Fit the common diameter by inverse variance weighting. Noise combines one
pixel with relative scale spread, a 0.3% floor and one pixel over the shortest
segment. A score increase of 3.84 is a heuristic sensitivity cutoff. Boundary
solutions, flagged silhouettes or inconsistent fits return the full sweep.
Default focal_ratios=[0.45,3] multiplies the long image dimension. This is a
chosen scenario range, never an observed distance or a confidence interval.
A single scale cannot separate focal length and range. Verify against an
independent physical measurement before using dimensions for manufacturing.

## P2 · Automatic ruler graduations

Run the ruler action through eyes or the CLI with one view. Example input for
a ruler with half-millimetre markings and circular apertures follows.

    {"views":[{"path":"ruler.jpg","tick_mm":0.5,"circular_holes":true}]}

Supply the physical pitch of the **smallest visible division**. Inspect the
overlay to rule out detection of every other mark, a second scale or repeating
texture. The program does not read units or labels. Orange marks show fit
samples and pink marks indicate reserved ticks. Green ellipses indicate hole
candidates. Optional view.segments is a list of objects with a and b pixel
pairs on the marked edge. The result is the distance projected along that edge.
Endpoints must lie within the observed range and within 3 mm of the tick line.

The detector votes for aligned ends of elongated contours, estimates local
pitch, fills small index gaps and refines intensity peaks across the tick band.
Every fifth peak is reserved for fit checks after detection. Fit a projective
coordinate u = u0 + s X / (1 + g X). A cubic mapping is used for in-range
ruler readings only if a second tuning split improves RMS by over 15 percent.
This empirical correction may absorb lens distortion, paper curvature or
printing error. It cannot identify their physical causes. Reported sensitivity
combines tick error and scale drift from five excluded blocks. It excludes
endpoint and pitch errors. Check ticks share the detection stage and cannot
independently certify absolute scale.

For rangefit, replace references with tick_mm in every view. Keep supported,
shared_lens_and_barrel, ruler_height_mm and manually selected sides as above.
The projective derivative gives the camera-space ruler axis for each candidate
focal length. If circular_holes is true, conjugate directions from candidate
ellipses constrain transverse tilt. Without agreement the solver uses minimum
transverse tilt. The local cubic is never extrapolated onto a raised object.
If fewer than half of the tested poses in a view meet the 2 px side residual
and 3 degree tilt limits, keep rejected projections in evidence.json and
use overhead scenarios for all views. Inspect pose_modes, projective_pass_count
and issues. A null estimate means no unique result. CSV residuals in ticksN.csv
are observed minus predicted in pixels along the ruler.

On two bottle photos the same 15 manually marked 10 mm spans yielded mean
absolute deviations of 0.0486 mm with RC.10 and 0.0183 mm with the local
mapping. These marks were reference inputs for RC.10. Across 81 hypothetical
focal ratios mean inter-view diameter disagreement rose from 0.0287 to
0.0351 mm and length disagreement from 0.1858 to 0.2244 mm. No independent
bottle measurements were available.
