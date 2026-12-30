# Measuring polyhedra from photos

Call engineering_eyes with action solid, or run `python src/eyes_cli.py solid options.json`. The agent assigns visible physical vertex IDs. No learned detector or CAD output. Run eyes survey and inspect original pixels first. Use the same rigid part, consistent IDs and native undistorted coordinates in every view.

## Geometry

AB is the positive X direction. Set A at the origin and C toward positive Y. The right hand rule points +Z toward the top. Match corners directly above A B C D with E F G H. Use P for a single apex.

| kind | base | top | unknowns relative to AB |
| --- | --- | --- | --- |
| box | ABCD rectangle | EFGH | depth, height |
| tri_prism | ABC triangle | EFG | depth, height, cx |
| tri_pyramid | ABC triangle | P | depth, height, cx, apex_x, apex_y |
| pyramid | ABCD rectangle | P | depth, height, apex_x, apex_y |
| frustum | ABCD rectangle | EFGH | depth, height, top_width, top_depth, offset_x, offset_y |

Triangle C is (cx,depth,0). The prism is a perpendicular extrusion. The frustum supports parallel rectangular faces with aligned axes and the top origin shifted by offset_x and offset_y. Coordinates and offsets can be negative. The width, depth and height must be positive. Use initial_ratios for plausible starts, expressed as fractions of AB. These are variable initial guesses. Try alternative starts when pose or visibility is ambiguous.

Example of one view inside views, with coordinates for illustration only

```json
{"kind":"box","sigma_px":2,"views":[{"path":"side.jpg","points":{"A":[280,600],"B":[950,620],"E":[280,240],"F":[950,260],"H":[380,160]},"corners":{"G":[[[420,161],[910,174]],[[960,250],[1020,198]]]},"checks":{"D":[380,510]},"f_px":1300}]}
```

- Include 4+ noncoplanar fitting vertices in each view. Omit hidden or reflected points. For a virtual sharp corner use two traces on straight portions of adjacent edges, each with 2+ pixels. Inspect extrapolation, angle and line residuals. Keep checks disjoint and independent of the traces.
- Use width_mm only for independently known AB. Without it, units are AB. Calibration of width is never independent validation. Distances include diagonals. Supplied principal is [cx,cy] in pixels, default image center. f_px fixes a square-pixel pinhole focal length. Omission estimates it separately per view. Correct lens distortion once upstream. Do not pass raw distorted observations as calibrated.
- Prefer 3+ different poses with parallax. With all four vertices of a triangular pyramid there are only two excess coordinates per calibrated pose and one per unknown-focal pose after fitting the camera. At least 3 calibrated or 5 unknown-focal poses are necessary for the five shape parameters. More may be needed. Do not invent hidden vertices to reach a count. If all fitted points lie on one face use eyes plane instead.
- Inspect eyes_image(report,layer="map1") etc. Yellow circles show fitted observations, cyan circles checks, green crosses model projections. Read per-vertex errors, RMS, local_sd and condition. local_sd is a linearized sensitivity using the robust Jacobian and assumed sigma_px. It excludes reference, lens, correspondence and model errors. RMS measures reprojection only. A rank test cannot rule out another isolated solution. Treat every output as review.
- Run tests/verify_solids.py for simulated correspondences. This test isolates geometry from detection.

## Research basis

[Criminisi et al.](https://robots.ox.ac.uk/~vgg/publications/2000/Criminisi00a/) describe projective metrology and the limits of metric inference. [Debevec](https://www.pauldebevec.com/Thesis/debevec-phdthesis-1996.pdf) uses parametric primitives and constraints across views. [Camera calibration from vanishing points](https://bmva-archive.org.uk/bmvc/1999/papers/38.pdf) motivates checking direction geometry. The implementation fits shared dimensions and individual poses directly by robust reprojection with SQPnP initialization. It does not run a vanishing-point calibration pipeline.

## Explicit constraints

Only when independently justified, pass fixed_ratios as a subset of the shape fields relative to AB. Fixed values are removed from optimization and cannot also appear in initial_ratios. For a known equilateral triangular base use {"cx":0.5,"depth":0.8660254037844386}. For a square base use {"depth":1}. centered_apex:true fixes P over the base centroid for either pyramid. Combining both on a triangular pyramid leaves height as the only free shape parameter. Mark fixed and derived dimensions as assumptions. Keep at least one free parameter. The unconstrained view-count requirements above may relax with verified constraints. Compare residuals against a less constrained fit whenever possible.
