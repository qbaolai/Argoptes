# Full-ring bolt layout hypothesis

RC18 checks whether all the supplied centers could form a single regular bolt circle in a common XY plane. The helper `infer_layout(features, limit_mm)` takes 5–128 observations with unique string `id`, `center_mm` as two coordinates and positive `diameter_mm`. Supply a finite prediction limit above 0 and at most 100 mm. Diameters screen for overlapping rims. They can differ and do not establish bolt size or fit.

A `candidate` records the fitted `center_mm`, pitch circle diameter `pcd_mm`, count, angular pitch and phase. Phase is the first station angle measured from positive X toward positive Y in the supplied frame, modulo pitch. Order wraps near zero. Use the IDs to associate `stations` with measurements. Each `expected_mm` is a prediction. Preserve observed coordinates and review deviations before constraining a CAD sketch. An `unresolved` result gives the rejection reason. No station is added or dropped.

## Model and checks

Sort the centers by angle around their centroid. For complex center coordinates z and roots of unity u[j] = exp(2πij/n), the least squares fit is

    c = mean(z)
    a = mean((z − c) conjugate(u))
    prediction[j] = c + a u[j]
    PCD = 2 |a|

Gross radial deviations over 20% of the mean radius and angular gaps differing from pitch by over 12% are rejected. Each row has leverage 2/n because the two columns 1 and u are orthogonal with squared norm n. The leave-one-out error equals the station residual divided by (1 − 2/n), conditional on this cyclic assignment. Its maximum must be at most the smallest of the requested limit, 1% of radius and 3% of adjacent chord length.

A linear deformation of a circle can introduce a component rotating in reverse. Its amplitude is |mean((z − c) u)|. If this exceeds both 0.2% of radius and 68% of the RMS residual, the layout is flagged for an elliptical trend. These conservative thresholds are heuristics. Mild ellipticity or angular irregularity below them can pass. Large noise can cause a genuine circle to be rejected.

## Reproducible geometry checks

Run `python tests/verify_layout.py` from the project root. Seed 718 generated 400 shuffled regular rings of 5–12 stations, 40 mm radius and independent Gaussian noise of 0.02 mm per coordinate. All passed a 0.15 mm prediction limit. Mean center distance error was 0.00897 mm. Mean absolute PCD error was 0.01170 mm versus 2.28703 mm for a naive mean of axis-aligned bounding box spans. That baseline misses extrema on sparsely sampled rings. The test separately verifies the analytical prediction errors against explicit refits.

All 245 negative cases were rejected at a loose 100 mm limit. These include a missing station, a partial arc, 1% and 10% axis compression, a shifted station, an extra center and a duplicate. A single 0.18 mm perturbation passes a 0.20 mm limit and fails at 0.15 mm.

These tests start from metric coordinates. They provide no independent evidence of camera calibration, physical measurement accuracy or actual design intent. Shared scale bias can survive all checks. Seeing every second hole of a twelve-hole ring gives the same centers as a six-hole ring. The reported count describes only the observed set. Check coverage against other views or drawings before using it for a digital twin.
