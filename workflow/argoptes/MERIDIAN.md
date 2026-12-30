# Meridian observations (experimental)

Run `python src/eyes_cli.py meridian options.json` or call engineering_eyes with action meridian on a server running this source. The agent chooses the physical landmarks and decides whether combining poses is justified. Use original upright, near-frontal images of a revolved part with a narrow tip, wider straight body and rounded shoulder. No pose recovery, lens correction or automatic landmark identity is implied.

```json
{"sigma":2,"views":[{"id":"front","group":"part-A","path":"example.png","tip":[220,70,26],"body":[220,480,100],"transition_y":322,"ticks_xy":[[40,70],[40,170],[40,270],[40,370],[40,470],[40,570],[40,670]],"step_mm":10,"support_mm_from_first_tick":60}]}
```

Coordinates are native pixels after orientation. Supply [center x, crown y, approximate tip radius] and [center x, sampling row, approximate body radius]. Choose a straight region clear of labels and neighbours. Set transition_y near the shoulder, roughly 0.18 body radii above the tangent. Omit the three scale fields for pixel observations. For conditional heights use equally spaced consecutive ticks in increasing image y and a shared base datum in mm from the first tick along that direction. Five or more ticks enable projective model selection. Ensure the upright ruler and part have comparable depth and share the same support.

Use distinct IDs and repeat a group only for independent poses of one physical sample. Two poses give a midpoint without outlier rejection. Inspect range_mm, omit_one_mm, raw edges, fit bounds and flags before accepting a dimension. Flagged rows stay in summaries. Vary bands and sigma, and retain disagreements. Different photos are not necessarily independent.

Read arrays using columns. Crown is the central quadratic intercept. Bands sample visible edges at radial fractions. Tangent estimates the straight wall junction. Wall95 is a radial inset of 5% of the supplied body radius from each fitted wall, averaged axially. Wall90 and wall98 use 10% and 2%. Shared95 forces common curvature and station for comparison. None identifies caliper contact automatically. Joint samples are normalized axial displacement from transition_y and radial offset from the initial wall estimate in units of supplied radius. Fit is offset, lean, junction, curvature. The four equal-height line hypotheses use horizontal, perpendicular to the part axis, mean slope and perpendicular to the ruler respectively. These are projections and can share scale bias.

Run tests/verify_meridian.py for an analytic silhouette check.
