# RC.13 · Find visible circular rims on a checked plane

Use `engineering_eyes(action="holes", options=...)` or `Argoptes holes options.json` to retrieve planar center coordinates and apparent diameters from one view of a flat face. The caller needs control positions in two directions and a separate set of check locations. No prior focal length, camera distance, known hole count or ChArUco board is required.

For automatic marker controls and one-command batch processing see [RC.19](RC19.md). The following instructions cover manual anchors.

## Inputs

This example describes a hypothetical frame with a known 100 × 64 mm control rectangle. Supply observations for your own image. Never copy these coordinates to a new photo.

```json
{
  "views": [{"path":"plate.png"}],
  "coplanar": true,
  "anchors": [[65,85,0,0],[565,85,100,0],[565,405,100,64],[65,405,0,64]],
  "checks": [[105,245,8,32],[525,245,92,32]],
  "diameter_mm": [5,18],
  "polarity": "dark",
  "max_check_mm": 0.5
}
```

- Choose one flat face. Set `coplanar` to true only after verifying that the control marks, check locations and rim edges lie on it. Raised scales, recessed bores and countersink walls can invalidate this assumption. A single straight ruler alone cannot resolve the required mapping.
- Enter each point as `[u_px,v_px,X_mm,Y_mm]`. Use pixels in the original decoded frame. The XY origin and positive directions follow the recorded control coordinates. Keep them consistent across images and with any design used for comparison.
- Use at least four anchors that span both axes. Surround every target. Use at least two distinct checks measured separately and well apart. Choose a length standard independent of the calibration print when practical. The software checks for repeated points and holds out check coordinates from fitting. It cannot verify their physical independence. An incorrect print scale shared by anchors and checks can still pass.
- Optionally give the view a `camera` path to a matched camera profile. Input points and image are corrected once. Without it, lens distortion remains a source of systematic error. Keep targets away from image margins. Do not provide a profile for a previously undistorted image.
- The default `max_check_mm` is 0.5 and the allowed interval is (0, 5]. The action rejects the mapping if either the largest fitted anchor error or the largest held-out point error exceeds this value. This is a gate on reference consistency. It gives no tolerance guarantee for the rims.
- Supply `diameter_mm` as a positive minimum and larger maximum in mm. Allow margin around the expected range so that selection does not hide a design discrepancy. Dark openings on a light face are the default. Use `polarity: "light"` for the opposite contrast. Aim for at least 20 pixels across the shortest apparent diameter and avoid glare, overlapping rings and occluded arcs.

## Inspect the result before using it

The response remains in `review` with scope `checked_plane_only`. A successful calibration can return zero usable features. Inspect every kept rim and the rejected regions. An empty list cannot establish absence of holes.

| Evidence | Interpretation |
| --- | --- |
| `map1.png` | Amber A markers and hull identify fitted controls. Pink C diamonds mark checks. Green curves show projected fitted circles. Yellow crosses mark their projected centers. Cyan dots sample retained edge points. Red crosses identify rejected candidates that reached refinement. |
| `holes.csv` | One row per retained rim with local ID, center X/Y, visible diameter, projected center, fit residuals and support. |
| `edges.csv` | All 128 sampled boundary positions per retained feature in image pixels and planar mm, signed radial residual expressed in approximate normal pixels and the keep flag. |
| `features` | IDs such as H1, `center_mm`, `diameter_mm`, `center_px`, seed values and model diagnostics. IDs follow sorted Y then X within this report. Check geometric correspondence manually across images. |
| `mm_to_px` | 3 × 3 homography from homogeneous planar XY to the displayed frame. Divide by the last component. All output pixels refer to the undistorted frame when a profile was supplied. |
| `anchor_errors_mm`, `check_errors_mm`, `max_check_mm` | Per-point residuals in input order and largest observed check residual. The input parameter of the same name sets the acceptance limit. |

A dark dot, a printed ring or a bevel may resemble a hole. Do not infer a through-hole, hidden bore diameter, thread, depth, manufacturing tolerance or fit from a circular outline. The nominal CAD diameter remains separate from this observation. Include an independently measured dimension or a check on a new pose before making a dimensional claim.

## Geometry and limitations

1. Fit the homography using anchors alone. Reject weak control geometry, nearby projective horizons and failed checks.
2. Seek closed contours on the pixel grid. Map each boundary into mm before initializing a circle. Under perspective the image ellipse center may differ from the projected physical center.
3. Project 128 equally spaced circle samples back into the image and evaluate directional intensity derivatives along the local normals. Locate subpixel transitions using weighted gradient centroids. Reject weak polarity, irregular interiors, missing pixels or limited angular coverage.
4. Fit a robust circle in mm using local projected normal scales. Require at least 90% total support, 70% per octant, RMS residual at most 0.4 normal pixels, no strong two-lobed deviation and a full rim inside the reference hull. Reject overlapping candidates. The thresholds target readable round openings and can exclude real holes. Early contour filters mean the rejection list is not a complete object inventory.
5. Record `gaussian_scenario_diameter_mm` separately as a sensitivity experiment. For a locally convex ideal step edge blurred by a narrow isotropic Gaussian, the approximate inward shift equals half the local curvature times the blur variance. We estimate variance from the normal intensity derivative and curvature from the projected arc. The alternative can be unavailable when blur is large relative to the local radius. Gamma, image sharpening, reflections and machining shadows can change the bias or its sign. This model never replaces the primary diameter or feeds the agent's geometry summary.

Residuals describe internal edge consistency. They exclude common scale, lens, plane, image response and control placement errors. Review the reported coordinates with their source evidence.

## Reproducible simulations

From a checkout with the project environment, run `python tests/verify_holes.py` and `python tests/verify_holes.py --stress`. The test renders a virtual plate by intersecting subpixel camera rays with a plane, sampling 4 × 4 positions per pixel. It varies orientation, camera distance, focal length, edge polarity, brightness gradient, Gaussian blur, sensor noise and distortion with a matched camera profile when used. Five round targets share the field with an oval, square, annulus, rim extending beyond the hull and partially covered disk. Calibration marks are synthetic observations supplied numerically. The test measures rim extraction once references are available.

The initial Windows reference run returned all 100 intended rims across 20 simulated poses with no retained distractors. Errors below are mean absolute diameter differences or mean Euclidean center distances in mm against analytic coordinates. Seed columns are the initial contour fits on the same retained targets. The two rows use different pose subsets, so their difference also includes pose effects.

| Reference coordinates | Target count | Seed center | Refined center | Seed diameter | Refined diameter | Gaussian scenario |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Exact | 50 | 0.01440 | 0.00205 | 0.24817 | 0.02381 | 0.00397 |
| 0.12 px noise per coordinate | 50 | 0.02768 | 0.02464 | 0.25321 | 0.02972 | 0.00620 |

The stress run uses ten new poses with matched noise at 0.12 px across five response conditions, recovering 50 of 50 targets per condition in this run. The inputs are paired, with the same plate layout throughout.

| Image response | Primary diameter MAE (mm) | Gaussian scenario MAE (mm) |
| --- | ---: | ---: |
| Standard synthetic | 0.02930 | 0.00617 |
| JPEG quality 32 | 0.02880 | 0.00612 |
| Anisotropic blur | 0.06664 | 0.02470 |
| Intensity exponent 0.55 | 0.19100 | 0.16610 |
| Intensity exponent 1.9 | 0.22088 | 0.24098 |

The broad-range test also rejected four concentric targets with strong competing boundaries or an opposite-polarity center. Additional trial images with one very weak secondary boundary (13 or 20 grayscale levels) returned only the stronger rim. Narrow diameter limits can also hide a competing rim. Inspect countersinks and stepped bores manually before assigning a diameter to any physical feature.

The regression in the last row is a reason to keep the scenario separate. These are software checks on synthetic images. A real plate and independent dimensional references are still needed to validate performance on physical parts.
