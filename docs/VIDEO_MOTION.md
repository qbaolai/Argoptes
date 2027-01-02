# Reading a motion candidate

Show one product through a complete action. Keep a textured patch visible on the base and a second patch on the moving part. A slow opening followed by closing gives a useful check. If automatic grouping selects the hand or the background, pass two disjoint first-frame rectangles as `base_roi` and `moving_roi` in the motion options. Each uses normalized full-image coordinates `[left, top, right, bottom]`.

The Python entry point is `video_motion.analyze_motion(samples, options)`. Give it at least six ordered frames of one uninterrupted product appearance, before removing duplicates. Each sample carries a BGR `image`, `frame`, `time_s`, `bbox` in pixels as x, y, width, height and an optional product `polygon`. The output contains one dominant pair at most. It never assigns a physical joint, a force, a material, a hard stop or a manufacturing tolerance.

| Output | Interpretation |
|---|---|
| `insufficient` | No defensible model. Check the trace for occlusion or too little motion. |
| `fixed` | No relative motion resolved among tracked points. A locked or unexercised mechanism can look identical. |
| `slide` | Signed displacement along the fitted direction relative to the first frame. The largest training displacement sets the positive direction. |
| `rotation` | The ordinary in-plane fit wraps the relative angle at ±180° and reports a pivot. The projected ellipse model estimates phase only. In both cases image Y increases downward and gaps or symmetry can hide turns. |
| `possible_flex` | Repeated anisotropic deformation of the moving patch. Check for out-of-plane motion, mixed parts or tracking error. |

`base_xy`, `moving_xy` and `predicted_xy` use the supplied image resolution. The last point shows where the moving center would be under base motion alone. Missing states carry a null value. The automatic reference is the dominant consensus, so inspect which patch became the base.

## Geometry and limits

The tracker uses forward and reverse Lucas–Kanade flow inside the product, rejecting inconsistent, out-of-mask or photometrically poor tracks. It fits two similarity transforms by RANSAC on the first half including the midpoint. Aligned reference patches refine the per-frame poses to reduce angular drift. The relative transform is the inverse base transform multiplied by the moving transform. A slide is a line fit through the initial displacement origin. For a rotation of the moving center c around p, its displacement is (I − R)(p − c). A least-squares fit estimates p from multiple angles.

The suffix checks the same direction or pivot. P95 residuals measure transverse or pivot consistency, with a threshold of the greater of 1.75 normalized pixels or 12% of the maximum training displacement. These heuristic checks share tracks with the fit. They cannot establish physical accuracy. Small arcs can look straight. [Sturm et al.](https://jsturm.de/publications/data/sturm11jair.pdf) report this ambiguity. See [PARIS](https://openaccess.thecvf.com/content/ICCV2023/papers/Liu_PARIS_Part-level_Reconstruction_and_Motion_Analysis_for_Articulated_Objects_ICCV_2023_paper.pdf) for separate axis and joint state metrics.

Default scope is `image_2d`. The caller may supply an image-to-mm homography `H` for every frame **only when both moving surfaces share the independently verified reference plane throughout**. Missing, singular or unsafe transforms fall back to pixels. A board behind a raised part does not establish its plane. The scope `plane_motion_estimate` is conditional on this caller assertion.

When the scale ratio k between patches changes enough and rotation is small, two diagnostics test an additional hypothesis. For a fixed camera and a fronto-parallel rigid face translating along a straight path, k = Z₀/Z. Then `depth_ratio_if_frontal` is 1/k, and `adjusted_px_if_frontal` is the projected displacement divided by k. Both vary linearly with travel for that model. Absolute scale remains unknown.

### Continuous in-plane movement

`continuous_only=True` tests 33–160 consecutive frames for a single slide or in-plane hinge. Each image can also be monochrome uint8. No manual anchors are carried into this route. Keep both patches visible. Include movement in both halves of the clip. An opening followed by a closing works well because the suffix exercises the model fitted during opening.

The estimator keeps the same feature chains from the first sample. Every frame must retain at least six inliers per group. The check interval must cover at least 12% of the observed span and at least two normalized pixels or 4°. An interrupted sequence, non-increasing timestamp, time gap over 0.35 s, hand or clipping flag, missing track support, abrupt jump, or inconsistent calibration prevents a combined result. A supplied metric calibration must pass throughout. There is no fallback to image space inside this mode.

Additional consistency checks limit relative patch scale change to 4.5%, detectable affine anisotropy to 7% on either patch, and peak transverse or pivot residual to 1.75 normalized pixels. The metric limit still applies. Undetected parallax, ambiguous part assignment and camera motion can mimic relative displacement, especially without plane maps. These checks cannot certify the absence of such errors.

`baseline_frame` marks the first frame. `end_offset` gives signed final displacement or angle relative to that origin. `observed_span` is the maximum minus minimum state value. `reversal_frames` records extrema only after a subsequent change of at least `reversal_threshold`, set to 10% of the span with a floor of two normalized pixels or 4°. A small end offset and a visible reversal suggest a return stroke. They do not prove contact, zero backlash or a physical travel limit.

### Oblique rotation

Keep the camera and base still and show a broad sweep in the first half of the take. Include texture on the housing and moving part. `projected_arc_only=True` tests the long-window model on at least 48 continuous image-only samples without manual anchors. The ordinary automatic entry point also tests it when a sufficiently long clip lacks two sustained similarity consensuses.

Under weak perspective, projecting a 3D point rotating about a fixed axis gives a displacement of the form `a (cos θ − 1) + b sin θ`, where a and b are 2D vectors specific to each point. The mean of several tracks follows the same relation. Fitting an ellipse through this initial centroid and transforming it to a circle therefore supplies a candidate phase relative to the first frame.

The fit uses the first half through the midpoint, setting aside every fourth frame. The suffix and withheld prefix frames check how well one phase explains all individual displacements. At least 12 stationary and 12 coherent moving tracks must be present, with at least 50° of fitted sweep, agreement between two disjoint feature subsets, and P95 reprojection residual no greater than 1.75 px on either partition. These checks share the original optical flow. The `projected_ellipse_phase` model cannot establish a 3D pivot, physical limits or an absolute angle. Perspective distortion, camera motion and other curved paths can still bias the estimate. The reported disagreement is a consistency check, not a confidence bound.

## Checks

Run `python -B tests/verify_video_motion.py`. In-memory tests cover a synthetic 0 → 24 → 0 mm slide with camera motion, a 40° hinge, texture changes across seeds, optional anchors, a moving locked assembly, anisotropic deformation, projection-only motion, depth change, inconsistent return, blank frames, occlusion and calibration fallback.

An additional comparison used 20 new hinge textures (seeds 81–100) with identical 25-frame camera trajectories. Replacing the patch refinement with the coarse pose gave mean absolute angle error 0.550° versus 0.023° with refinement on 500 states with exact plane transforms. Median pivot offset fell from 0.862 to 0.028 mm. Without a plane, 489 of 500 states were supported and angular MAE fell from 1.314° to 0.043°. These idealized cases use a rendered planar patch and known transforms.

The continuous regression runs six camera/texture settings per mechanism, with 33, 60, 91, 120, 150 and 145 frames. The last sequence contains two complete cycles. All 12 series were supported, with every reversal within one frame. Each mechanism contributed 599 states including 295 suffix checks.

| Simulated mechanism with exact plane maps | MAE | P95 | Maximum | Suffix MAE |
|---|---:|---:|---:|---:|
| 24 mm slide | 0.00776 mm | 0.01734 mm | 0.02793 mm | 0.00800 mm |
| 40° hinge | 0.02503° | 0.06155° | 0.09288° | 0.02622° |

Without plane maps, one 95-frame slide had a maximum error of 0.051 px and one 95-frame hinge reached 0.137°. The continuous estimator abstained on fixed, flexing, depth-changing, occluded, inconsistent-return and oblique examples. These are synthetic regression results with generated texture and known transforms. They do not bound errors for a real lens, printed target or raised part.

Add `--motion-sweep` to replay 14 additional simulations sampled with seed 47291 after fixing the thresholds. All 713 slide states and 788 hinge states were supported. Slide MAE was 0.00654 mm, with mean direction error of 0.01676° across seven clips. Hinge MAE was 0.03833°, with mean center offset of 0.05956 mm across seven clips. These use the same planar generator, so they test new textures, durations and camera amplitudes within that model.

Twelve synthetic oblique 93° rotations with a return stroke gave 1,044 estimates with mean absolute error 0.257°, P95 0.642° and maximum 1.095°. Five negative cases tested a slide, a curved translation of a rigid patch, an inconsistent suffix, occlusion and a moving camera. All five abstained. An additional 20 textures using seeds 901–920 and independent projection ratios sampled uniformly from 0.57–0.83 yielded 1,740 states with MAE 0.238° and maximum 1.646°. These simulations use affine projection, which exactly matches the assumed geometry.

### Public RGB sequences

[Martín-Martín, Eppner and Brock, RBO Dataset](https://tu-rbo.github.io/articulated-objects/) ([paper](https://arxiv.org/abs/1806.06465), [Zenodo](https://zenodo.org/records/1036660), CC BY 4.0). Place the four original RGB/CSV `.tar.gz` archives below in a folder. Pass that folder to `tests/verify_video_motion.py --rbo`. The script reads the archives directly, checks the published MD5 values and gives the tracker RGB frames and one fixed product rectangle per sequence. Motion capture is used only for scoring.

| Sequence | Supported frames | Full-clip decision |
|---|---:|---|
| ikea08_o | 82/82 | Projected slide |
| ikea09_o | 89/89 | Projected ellipse phase for cabinet door |
| pliers13_o | 76/172 | Insufficient, manipulation and occlusion |
| foldingrule09_o | 99/175 | Insufficient, multiple links and occlusion |

For the drawer, interpolate joint state 0 at RGB timestamps within the motion-capture interval. Normalize each trajectory separately using its first and last eight matched samples' medians. This scores the shape of a single closing stroke. The active subset lies between 5% and 95% of reference travel.

| Signal | MAE on 80 matches | P95 | MAE on 17 active samples |
|---|---:|---:|---:|
| Projected displacement | 2.297% | 10.592% | 8.003% |
| Displacement divided by k | 1.165% | 4.276% | 2.726% |
| Inverse scale ratio | 1.099% | 3.584% | 1.129% |

For the door, the previous similarity tracker supported 20 of 89 frames and returned no full-clip candidate. The new model used 34 fit and 55 check frames. We interpolated joint state 1 at the 87 RGB timestamps in range, converted radians to degrees and subtracted each signal's first matched angle. No amplitude scaling was fitted. The excursion was 77.293° against 80.413° from motion capture. MAE was 2.247°, P95 3.083° and maximum 3.235°. MAE over 20 active samples between 5% and 95% of reference travel was 1.847°. At 640 px long edge the candidate survived JPEG quality settings 80, 85, 90 and 94. At 480 px the estimator abstained.

Both successful sequences informed development. This is limited evidence on two mechanisms, with no independent validation in mm. The pliers and folding rule still lack a supported full-clip model. Local windows can show motion without establishing a consistently tracked assembly over an entire take.

Each metric frame needs a `hull_px` as well as a checked homography. A tracked trajectory, inferred center or pivot outside the hull disables metric motion. The peak residual gate is at most 0.20 mm. The estimator then retries in image coordinates. Every constraint is a candidate.

### Studio integration

The ordinary `windows` start a fresh reference at each gap or after 32 frames. An accepted continuous series replaces its overlapping short windows and uses one baseline. Compare values within one winning window only. If no in-plane series passes on a continuous image-only sequence of 48–160 frames, the separate `projected_arcs` route can test an oblique rotation. Long runs use monochrome frames with a maximum long edge of 640 px. A gap, hand or clipping flag interrupts them. Manual motion anchors take precedence. The `superseded_windows` entries are retained for diagnosis and excluded from the active states and constraints.

On 73-frame H.264 synthetic clips resized from 960 × 600 to 640 × 400, a single accepted series replaced three short windows per clip. With exact maps supplied, maximum errors were 0.008 mm on a slide and 0.089° on a hinge. The uncalibrated slide gave a maximum error of 0.028 preview pixels. This checks codec and pixel-center transforms with known product regions. It bypasses board detection and segmentation.

The H.264 clip test recovered all 87 states of one simulated return stroke with peak absolute angle error 0.635°. Inserting a missing detection or a hand or clipping flag at the midpoint prevented fitting across that interruption. For the RBO door, supplying a fixed cabinet rectangle and re-encoding through `video_source.Clip` gave 2.120° MAE, 2.904° P95 and 2.994° maximum over 87 matches. This check isolates the codec and motion windows. It bypasses automatic segmentation and hand detection. Actual hand flags can prevent an arc in an automatically segmented video.
