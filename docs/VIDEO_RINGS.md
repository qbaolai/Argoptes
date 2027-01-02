# Checking a ring in a frame

Use a face-on view with both rims in focus. Keep the joint, fingers and hard reflections clear of the edges. Review the two outlines separately. A split ring or polished bevel can show several concentric contours. Choose a different view if an outline follows a reflection.

`video_rings.rings(sample)` takes a native BGR image, its product box in pixels as x, y, width, height, the frame number and optional polygon, time and calibration. It returns either no observations or four full axis lengths for the best nested pair. Major rows include a closed rim to render by joining 64 ordered samples in `ellipse_px`. All endpoints and rim samples use decoded image pixels.

| Scope | How to read the values |
|---|---|
| `image_contour` | Major and minor axes in pixels on the original image. |
| `board_projection` | Major and minor axes fitted after mapping the edge points onto a nominal reference plane, in mm. A raised or tilted object can have a different diameter. |

The projection requires calibration on the same frame, numerical support for the nominal plane and the full outlines inside its control hull. The mapping includes any validated local correction. Missing support, a singular transform or an optical-flow bridge gives pixel axes instead. Where `pixel_check` is false, the calibration passed the board-unit check only. Review `holdout_px` and `holdout_mm` before interpreting a projection. The rows always carry `conditional=false` and confer no physical diameter, circularity or manufacturing constraint.

## Detection

Overlapping Canny edge arcs propose ellipses. At native resolution the detector searches along the normals of 128 angular samples and requires gradient alignment within about 28°. Four rounds of successively narrower fitting limit interference from adjacent reflections. Each outline needs at least 64% support with no single angular gap exceeding 32% of a turn. The selected pair must pass center, nesting, thickness, image-boundary and product-region checks. `coverage` is the fraction of supported angular samples. An embossed circular pattern can pass all these checks even without a hole. A clipped, very thin, oblique or partially covered ring may be skipped.

## Checks

Run `python -B tests/verify_video_rings.py --varied`. Twelve synthetic rings at six orientations with and without a tab gave all four lengths within 3 px. Blank, square, solid disk, half-covered, clipped and checkerboard cases produced no pair. Tests also verify that endpoints map back to axis lengths under perspective, and exercise fallback to pixels.

In the optional seeded sweep, 60 rings on plain, low-contrast and cluttered backgrounds produced 60 pairs. Maximum absolute axis error against drawing coordinates was 1.65 px or less. The rasterized edges introduce a positive offset. None of 80 squares, disks, random-line backgrounds and checkerboards produced a pair. These simple synthetic cases do not cover reflective material or all possible false positives.

### Development footage

One nail clipper and ten related phone photos were inspected locally using the first proposed product per view. Four photos returned pairs. Three photos had no product proposal. The detector also found the two rims in video frame 18. The following values are projections onto the printed reference. All three failed the additional pixel holdout check.

| View | Outer axes, nominal mm | Inner axes, nominal mm |
|---|---:|---:|
| Frame 18 | 21.20 × 18.29 | 19.35 × 16.95 |
| Photo 2736 | 21.34 × 18.24 | 18.54 × 15.68 |
| Photo 2738 | 20.84 × 20.35 | 18.25 × 16.94 |

Other supported photos yielded pixel axes only. There is no independent reference diameter or labeled visibility per frame. These counts reflect coverage during development and cannot establish recall or physical accuracy.
