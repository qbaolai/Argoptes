# Unknown cameras with a measured 3D fixture

Use `rig` for static landmarks when the camera calibration, subject distance or focal length is unavailable. Each view may use different intrinsics. The known XYZ positions of the fitting points provide scale. An ordinary flat ruler or a single printed sheet cannot provide the required volume.

## First run

In PowerShell, from a source checkout with the RC Python environment, generate a complete synthetic case. Use a fresh output folder.

```powershell
$p = ".venv/Scripts/python.exe"
& $p -c "import sys; sys.path.insert(0,'tests'); from verify_rig import render,scene; render(scene(seed=700,noise=.25,third='oblique'),'.work/example-rig')"
& $p src/eyes_cli.py rig .work/example-rig/options.json
```

Alternatively pass that JSON object to `engineering_eyes(action="rig", options=...)`. Inspect each `mapN` layer. This example is a rigid constellation of labeled points with synthetic pixel noise. The solver takes the supplied correspondences as observations. It does not detect natural features in the images.

## Prepare a measurement

1. Measure two or more tiers of fixed reference marks in one coordinate frame. Place the work inside the volume spanned by these marks. Measure assembled heights and both horizontal scales. A practical starting fixture spans about 150 by 110 mm with 8 perimeter anchors at each of two heights separated by 30 mm. Use more marks if parts occlude the fixture.
2. Reserve at least three noncollinear XYZ check marks. Choose at least two distinctly oriented lengths measured by a separate instrument. Use a long horizontal span and a vertical step. Include a third independent span if measuring across both horizontal axes. The check lengths must use four or more separate points. Neither fitting marks nor check marks nor the measured part can double as their endpoints. Bars printed with the same scale error as the fixture can pass incorrectly.
3. Capture the same rigid state from two angles, starting around ±20° from normal. Use images with negligible or previously corrected lens distortion. Never apply a lens profile twice. Identify the same physical points in each view. Reflections, moving silhouettes and tangencies generally change material points as you move.
4. Supply pixel positions in the full decoded image used for the report. Give each point a unique short ID with letters, digits, underscores, periods or hyphens, starting with a letter, digit or underscore. Match each physical point by ID across views. Choose the error limits before viewing the result.

| Option | Meaning |
| --- | --- |
| `undistorted` | Required true. No separate camera file. |
| `anchors` | Object mapping 10–250 IDs to [X,Y,Z] in mm. Each view must see at least 10, with a full-rank, well-spread 3D subset. |
| `checks` | Object mapping 3–50 reserved IDs to [X,Y,Z] in mm. At least three noncollinear checks per view. |
| `bars` | Array of 2–12 objects like `{"ids":["J","K"],"mm":103}`. Held out from calibration. |
| `lengths` | Array of 1–120 target pairs such as `[["P","Q"],["R","S"]]`. |
| `views` | 2–10 objects. Each supplies `path`, the same nonempty `state` label and `points` mapping visible IDs to [x,y] pixels. |
| `sd_px` | Assumed independent coordinate noise in pixels, default 0.5. |
| `limit_px` | Maximum residual norm per observation, default 2 px. |
| `limit_mm` | 3D check limit and local sensitivity threshold, default 0.5 mm. This is a screening parameter only. |

Each non-anchor point needs observations in at least two images. Both ends of each requested length must share at least one image so the measurement can be traced visually.

## Interpret the result

* `checks_passed` gives `xyz_mm` in the fixture frame and `dimensions.lengths` with endpoint IDs, distance, local conditional standard deviation and shared overlay layer names. A third-view suggestion for a checked pair gives two directions from the anchor centroid toward candidate camera positions. Pick the side with fewer occlusions. This is a geometric heuristic, with no visibility or error guarantee.
* `review` withholds all target lengths and XYZ when a geometric gate fails. Open `issues`, `next_action`, `poses`, `tracks` and `bar_checks`. A missing or malformed observation, singular calibration or duplicate image rejects the request.
* `mapN.png` shows fitting anchors in orange, held-out marks in pink with white circles at the predicted locations, and independent bars in blue labeled by their reference values. Green segments are conditional 3D distances. Red segments are withheld. `rig.csv` leaves withheld values blank. Each overlay and the CSV have recorded SHA-256 hashes.
* The agent still needs to review all evidence and check critical dimensions independently. This procedure cannot detect some correlated errors, hidden geometry, or a consistent ID swap. It does not certify a tolerance.

## Model and gates

For each camera, normalize world and image coordinates by their centroids and RMS radii. Initialize the 3 × 4 projection matrix by homogeneous DLT, fix its scale at the anchor centroid, then minimize pixel residuals using a soft L1 loss. Every fitting anchor is still checked. A bad anchor cannot silently disappear. The smallest singular value of the centered anchor coordinates must exceed 5% of the largest **in each image's visible subset**. A second tier visible in another image cannot rescue a flat subset. Weak rank separation in the DLT equations also rejects the view.

Triangulate each point by a least-squares intersection of rays followed by reprojection refinement. Require front-facing solutions, at least one ray pair with acute intersection angle ≥10°, target positions inside the anchor hull allowing the selected mm limit, pixel checks and independent 3D checks. The measured bars must agree within 70% of the mm limit. At least one must span 30% of the maximum anchor separation. Require a pair of bars whose absolute direction cosine is ≤0.85. For shallow fixtures also require sensitivity to the weak axis and at least 40% depth coverage along it.

Each requested distance needs a reference bar within 30° of its direction and at least 70% as long. Transfer the longest such bar’s relative discrepancy to the measured span and compare it with the mm limit. This is a screening heuristic. In a synthetic case with only Y compressed by 1%, checks along X and Z were exact but a 57 mm Y measurement became 57.576 mm. The directional check blocks that result. Two measurements close in direction can still suffer different biases.

Propagate local pixel perturbations through camera fits and triangulation. For each requested length, subtract the shared camera perturbations of its endpoints before computing variance. Treat the assumed landmark errors as independent. Withhold lengths when twice the local conditional standard deviation exceeds the mm limit. The estimate excludes fixture uncertainty, ID errors, shared bias and lens distortion. It cannot be interpreted as a calibrated coverage interval.

## Synthetic regression checks

Run `python tests/verify_rig.py`. The forward model uses OpenCV pinhole projection, off-center principal points, focal lengths from 1600 to 1990 px and nominal distances from 260 to 330 mm. It evaluates a 57 mm span and 25 mm elevation difference. The comparison uses an unguarded linear camera and linear triangulation fit. A bad trial has either dimension in error by more than 0.5 mm. Each condition reuses 24 camera seeds to make paired comparisons.

| Condition | Bad linear trials / 24 | Returned by rig / 24 | Bad returned |
| --- | ---: | ---: | ---: |
| 44° separation, σ = 0.25 px | 0 | 23 | 0 |
| 4° separation | 15 | 0 | 0 |
| 1% horizontal shrink of anchors and XYZ checks | 22 | 0 | 0 |
| Uncorrected radial distortion k₁ = −0.25 | 24 | 0 | 0 |
| Upper tier raised 1.3 mm without updating its coordinates | 24 | 0 | 0 |
| 44° separation, σ = 1 px | 8 | 0 | 0 |

The main improvement here is detection of unreliable geometry. The stricter gates also discarded usable cases. On the 23 accepted clean trials, height P95 absolute error increased from 0.198 to 0.206 mm, while horizontal P95 changed from 0.1025 to 0.1024 mm.

A separate test reuses 64 new camera seeds to compare an extra viewpoint with a 44° pair. All trials returned measurements in each condition.

| View arrangement | Horizontal P95 absolute error (mm) | Height P95 absolute error (mm) |
| --- | ---: | ---: |
| Pair only | 0.0784 | 0.2025 |
| Pair plus near-centered view | 0.0707 | 0.1969 |
| Pair plus view tilted 30° in the perpendicular direction | 0.0668 | 0.1357 |

These results assume available and correctly matched pixels. The simulator does not model occlusion, lighting or detector failures. Real-world validation against an independent instrument remains outstanding.
