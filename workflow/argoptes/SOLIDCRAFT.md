## SolidCraft workflow v1 for full photo-to-CAD reconstruction

Apply these defaults to every full 3D reconstruction from an image, frame or scan, including short requests. Keep the existing evidence, measurement and delivery steps. Honor a narrower request. Keep private projects separate from the reusable workflow.

1. Prefer confirmed physical measurements over estimates. Maintain a ledger of stable parameter names, nominal values, units, sources, confidence and dependent dimensions. Separate physical dimensions from placements, cutter travel and other construction inputs.
2. Seed numeric sketch geometry with shared endpoints. Use horizontal, vertical, coincident, symmetric, tangent and equal relations where appropriate. Create visible native driving dimensions with sketch.dimension, named expressions and staggered text_at positions. Avoid mass fixing, expression-locked vertices and artificial datum locks. Inspect each saved sketch for actual dimensions and resolvable constraints. Zero DOF alone is insufficient. Link mating geometry. Test an envelope edit and a local feature edit after reopening, restore and check both separated and assembled interference where applicable.
3. Use the installed SolidCraft CLI modeling guide and command schemas. Start drawings with drawing.create and iso-a3-part where applicable. Set first-angle projection explicitly, mm, sheet scale, title and revision. Remove unconfirmed template tolerances. Attach dimensions to real geometry using drawing.dimension.from_model or drawing.dimension.add. Resolve skipped dimensions. Cover lengths, diameters, depths, locations, patterns and useful sections with coordinated sheets and a named dimension atlas. Follow ISO 5456-2 and ISO 129-1 conventions. Run drawing.check or CLI check, inspect the rendered PDF and PNG, reload DXF and verify actual values. Report limitations and avoid certification claims.
4. Deliver standalone Dimensions.html, CAD/book.json and a validated, model-specific delta importer in the offline ZIP. Link the page directly. Use scripts/dimensions.py and scripts/dimensions.html for linear profiles, or extend for the actual geometry. Keep the native projection and section available. Provide Vietnamese and English, part navigation, all driving names, visible clickable dimension lines, immediate 2D updates from shared expressions, saved drafts, reset and changed-only JSON. Clearly label schematic geometry, helper dimensions and static references. Never imply the HTML edits the native file directly.
5. Check every editable name against the saved CAD ledger. Test both languages, every dimension binding and an actual edit, reload, export, candidate rebuild and restoration. Validate model ID, base revision, units, allowed names and finite values. Apply only changes to a new candidate, never execute user expressions. Recheck fits, drawings and evidence. Refresh all derived artifacts after acceptance. Confirm ZIP inclusion of the page, ledger and importer alongside the existing archive checks.
6. When sharing workflow code use an isolated branch and worktree based on the current remote. Preserve concurrent edits. Never publish project photos, local settings or CAD files as workflow examples.

### Offline page generator

Run Python 3.11 with a new destination from the skill directory.

    python scripts/dimensions.py /path/to/CAD/book.json /path/to/Dimensions.html

The JSON below demonstrates the input format. Use a unique revision for each accepted baseline. Each dimension lists a driving key, axis and two projected witness points. The absolute projected distance must match the absolute parameter value. Coordinates may use numeric arithmetic over parameter names. A circle is a pair containing its centre point and radius. Add optional signed parameter names in signed, a zero-based part index in initial, and optional references as pairs of bilingual captions and base64 PNG data. Names and captions are ordered Vietnamese then English.

    {"model":"Plate","revision":"A","parameters":{"Width":40,"Height":15},
     "parts":[{"id":"Plate","name":["Tấm","Plate"],"views":[
     {"name":["Mặt đứng","Front"],"paths":[[[0,0],["Width",0],["Width","Height"],[0,"Height"]]],
     "dimensions":[["Width","x",[0,0],["Width",0]],["Height","y",[0,0],[0,"Height"]]]}]}]}

For the example, editing width alone exports {"model":"Plate","revision":"A","unit":"mm","changes":{"Width":41}}. The page redraws the expressions supplied by the ledger. It does not solve the SolidCraft constraint system. Add dedicated views or extend the page for angles, free curves, nonlinear dependencies or other geometry that this linear schema cannot represent. Document any partial coverage.
