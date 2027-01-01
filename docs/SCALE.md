# Checking a graduated ruler

Use the `ruler` action through the CLI or `engineering_eyes`. Work on a single decoded image, with endpoints in its original pixel coordinates. Use this path for distances **along the selected ruler edge**. A separate physical plane, a raised feature, depth and perpendicular distances all need other evidence.

## Take and read the image

1. Keep the printed numbers, units and target intervals visible. Avoid glare. Read two or more printed values by eye and convert the differences to millimetres. Never derive a control length by multiplying a count by the step being tested.
2. If the step is known, pass `tick_mm` and at least one separate `numbered_spans` entry. For unknown step, omit `tick_mm` and supply at least two spatially disjoint numbered intervals. Each interval should cover at least 20 visible graduation spacings. Use longer spans when possible.
3. Pick the centers of the numbered marks close to the graduated edge. Reserve different endpoints for every target segment. Avoid passing the edge of a second object through these coordinates.
4. Inspect the returned map. Orange marks show detected ticks, pink marks show the portion reserved for fitting diagnostics, red lines mark competing rows or failed checks, and green span labels show controls. Controls are labelled with the measured and stated lengths. Cyan AXIS labels show conditional results. RAW labels preserve diagnostic results withheld from the agent.
5. If multiple rows are visible, crop detection to one with `ruler_roi` in integer `[x, y, width, height]` form. Include both controls, the target and enough margin around the ticks. All endpoints stay in full-image pixels. If a tilted ruler cannot be isolated this way, take a clearer image.

## Input

Illustrative coordinates on an ideal horizontal line with 10 pixels per half-millimetre. Replace every point with an observation from the actual image.

```json
{
  "views": [{
    "path": "D:/example/ruler.jpg",
    "ruler_roi": [45, 240, 1420, 140],
    "tick_mm": 0.5,
    "numbered_spans": [
      {"a": [100, 300], "b": [500, 300], "mm": 20},
      {"a": [600, 300], "b": [1000, 300], "mm": 20}
    ],
    "segments": [{"a": [1100, 300], "b": [1300, 300]}]
  }]
}
```

For a known step both numbered intervals act as checks. Omit `tick_mm` in this example to use the first interval to fit an effective pitch and reserve the second for a check. This is explicit numerical input. The software does not read or verify printed digits automatically. A `mm` value embedded in a target segment never supplies a control. Keep `tick_mm` in the automated ruler mode of `rangefit`.

## Interpret the output

Use the agent-facing values or read `scale.segments[i].conditional_mm` **only when present**. The legacy `mm`, `sensitivity_mm`, `tick_mm`, pixel scale and CSV stations remain visible even if a check failed. They document the candidate transformation and preserve older integrations. They cannot authorize CAD edits. Always inspect `scale.decision` and each segment's `reason`. A query reusing a control endpoint can be withheld while the scale has passed.

| Reason | Meaning and action |
|---|---|
| PITCH_PLAUSIBLE | The control agrees within the diagnostic threshold. Inspect the selected row and endpoints. Use conditional results only along the calibrated axis. |
| NEED_NUMBERED_SPAN | Verify an interval between printed numbers. Even a comb can produce a regular track. |
| MULTIPLE_ROWS | Choose a single row using the ROI. A reversed tip of the same tick can also look like another track. |
| WEAK_HALF_TICKS | Inspect for faint ticks halfway between detected ticks, then refocus or improve lighting. |
| SCALE_CONFLICT | The inferred span disagrees with a control by more than 2%. Recheck the step and units. There is no automatic factor-of-two correction. |
| SHORT_CONTROL | Use a longer independent numbered interval. |
| AMBIGUOUS_COUNT | The measured count is too far from an integer for unknown-step mode. Repick the printed marks or specify the pitch. |
| REUSED_CONTROL | Supply a second control outside the fitted interval with separate endpoints. |
| REUSED_ENDPOINT | Select different target endpoints. Shared endpoints do not validate a target. |

Malformed inputs, absent tracks, inadequate coverage, off-axis points and extrapolation can be rejected before a report exists. Preserve such attempts in the trial count. The check does not certify a physical reference. Two intervals on the same ruler can agree even if the print scale is wrong.

## What the checks test

- A fractional linear 1D projection can fit every second graduation with a small residual. Reserving a subset of already indexed ticks tests interpolation but cannot resolve this integer ambiguity.
- The detector groups candidate rows by orientation, separation and whether opposing tips share the same strip of ink. It records up to eight distinct hypotheses, including the selected candidate. Fragments, crossing lines or a strong secondary pattern can still confuse this heuristic.
- The halfway test samples the original image at 27%, 50% and 73% of each apparent single-step interval, at seven inward offsets. It accounts for dark and light ink. If at least 70% show a same-polarity center response exceeding four gray levels and the median reaches six, it flags the track. It needs at least twelve intervals with a median spacing of nine pixels. Fully absent alternate ticks leave no such signal. `no_signal` and `insufficient` never prove the pitch.
- In unknown-step mode, the first numbered difference divided by the nearest whole number of observed intervals defines the effective pitch. This can be a multiple of the physical smallest step. A separate numbered span must agree, and a count farther than a quarter interval from an integer is flagged. Unit conversion rescales the station coordinates and projective gradient without refitting to the checking span.
- The 2% agreement criterion screens gross errors. It does not establish measurement accuracy. `sensitivity_mm` reflects local fit error and scale variation under the model. It excludes print accuracy, marking bias, mistaken numbers, lateral tilt and height above the ruler.

## Regression tests

Run `python tests/verify_ruler.py` and `python tests/verify_scale.py` from the repository root with the build environment. The first checks the original interpolation and pose contract. The second includes tilt and scale changes, faint and missing alternating ticks, separate rows, ROI offsets, disjoint controls, rejected endpoints and report hashes. All images in those tests are synthetic.
