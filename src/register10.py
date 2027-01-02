def register(m):
    from eyes11 import run
    from mcp.server.fastmcp.utilities.types import Image

    @m.tool()
    def eyes(action: str, options: dict) -> dict:
        """Read-only engineering evidence. No GUI changes. Start survey with options {views:[{path,roi?:[[x,y],[x,y]],visible?:[tags]}],targets?:[tags]}. Open sheet via eyes_image. candidates {views:[{path,roi?,ignore?:[polygons in original px]}]} returns line and ellipse hypotheses, original rim samples in pixels JSON. target {} returns printable A4 SVG. For plane use target:true instead of anchors/checks with that board; print_verified:true only if both bars measured. Reuse candidates in plane with identical view/roi/ignore and selected:["E1","L2"], features_verified:true only after inspection. E fits rim, L2 endpoints named L2.1,L2.2. All coordinates original decoded pixels. plane: {views:[{path,camera?:lens JSON}],anchors:[[u,v,Xmm,Ymm],...](4+),checks:same independent rows,points:{id:[u,v]},coplanar:true only if verified,limit_mm?:0.5,lengths?:[[a,b]],angles?:[[a,vertex,c]],circles?:[[5+ distributed rim IDs]]}. spatial: {views:[{path,camera,anchors:[[u,v,Xmm,Ymm,Zmm],...](6+ noncoplanar known fiducials),checks:same independent rows,points:{id:[u,v]}}],limit_px?:2,lengths?,angles?}. Same rigid frame and physical IDs across photos, no reflections or hidden points. Inspect issues and rejected before use. Never infer material or tolerances."""
        return run(action, options)

    @m.tool()
    def engineering_eyes(action: str, options: dict) -> dict:
        """Mechanical observations only. Read eyes_image(report,layer='map1' or 'sheet').
        For ruler, holes, rig, stepcal, rangefit, cadcheck, pattern or network prefer brief_only:true in options to avoid raw numbers. Returns scoped observations, review HTML and receipt. Reopen with brief {receipt:{report,sha256}}. Never use raw rejected numbers or write CAD automatically.
        ruler: views:[{path,tick_mm?,numbered_spans:[{a:[u,v],b:[u,v],mm}],segments:[{a,b}],ruler_roi?:[x,y,w,h],circular_holes?:true}]. Confirm 20+ intervals per control, two disjoint spans without tick_mm. Axis only. For rangefit replace references in each view with tick_mm and numbered_spans.
        holes: views:[{path,camera?}],coplanar:true,anchors:[[u,v,X,Y],...] 4+,checks:same 2+,diameter_mm:[min,max],max_check_mm?:0.5. For the eight-marker target use target:true and print_verified:true instead of anchors/checks, flush work area only. Inspect all candidates. See HOLES.md.
        rig: undistorted:true,anchors:{id:xyz_mm,...},checks:same,bars:[{ids:[a,b],mm},...],lengths:[[a,b],...],views:[{path,state,points:{id:pixel}}]. Stationary assembly, noncoplanar known anchors, independent check bars. See RIG.md.
        stepcal: one normal view with two known scale heights and independent checks on a supported circular cylinder. See RC19.md.
        pattern: 2-10 holes receipts from different poses, same_xy_frame:true, limit_mm,match_mm. Or replace receipts with captures:[holes options,...] to process all images. Mean XY and diameter only if views agree. Layout is a hypothesis.
        cadcheck: receipts:[{report,sha256},...],limit_mm,distances?:[{id,ids:[A,B],mm}]. For holes add same_xy_frame:true,match_mm,holes:[{id,center_mm:[x,y],diameter_mm}]. For rig use measured point IDs. No CAD edits.
        rangefit: supported:true, frontoparallel:true, shared_lens_and_barrel:true, views:[{path,references:[{a,b,mm},...],ruler_height_mm,sides,ends?}] as cylinder. focal_ratios?:[0.45,3] over long side. Scenario bounds only when estimate null.
        selfcal: shared_camera:true, views:[{path,charuco:{} OR stations:[[u,v,u2,v2,mm],...],width_mm OR anchors:[[u,v,X,Y],...],checks, object?:pixels,points?:{id:pixel}}]. Static scene. shape?:{kind:box|cone|sphere|barrel,origin_mm:[x,y],dimensions_mm:[L,W,H]|[R,H]|[R],yaw_rad?}. landmarks?:{id:xyz},constraints?:[{kind:parallel|perpendicular|concentric|symmetry,ids:[a,b,c,d],sigma}]. See GUIDE.
        cylinder: views:[{path,camera}], supported:true, sides:[left,right] each 3+ [x,y] on straight circular barrel silhouettes. Board anchors and checks as fit2d. Optional ends:[{line:[[x,y],[x,y]],radius_mm},...] two opposite projected rim tangent lines. Without camera use sensitivity:{references,camera_heights_mm,ruler_height_mm} only as hypotheses. Read map1 and review flags.
        bundle: spatial inputs with 2-10 calibrated views, each with checks, same rigid state string and optional sd_px. Review baseline vs candidate and mapN.
        fit2d: one view. Choose one scale mode: references (2-64 measure reference objects on ONE plane), charuco:{} (7x10, 24/16 mm DICT_4X4_50, optional size, square_mm, marker_mm, legacy, limit_px), reference as measure OR view.camera profile plus top-level anchors (6+) and checks (2+) rows [u,v,Xmm,Ymm] with feature height_mm toward lens, features:[{id,a,b,kind?:gap|circle|ellipse,minor_px?,search_px?,span_px?,cad_mm?}]. Seed endpoints across parallel edges or opposite rim. Read maps and residuals.csv.
        measure: views:[{path}], reference:{a:[x,y],b:[x,y],mm:number}, segments:[{id,a:[x,y],b:[x,y],cad_mm?:number}]. One near-frontal plane, decoded pixels. Read map1 through mapN and points.csv.
        inspect: views [{path,angle?:[az,el],regions:[{id,roi:[[x,y],[x2,y2]],visible?,mode?:raw|clahe|edge|red|green|blue}]}],targets?:[ids]. Reuse id per physical feature; sheet indexes native mapN.
        audit: optional max_p95_px. review selects by fitting views only, then checks holdouts. versions [baseline binary STL,revision,...] same frame. views [{path,outline,canvas?:[w,h],holes?:[polygons],ignore?:[polygons],angle:[az,el] or pose:[az,el,roll,cx,cy,pxPerUnit,inverseDistance] relative to baseline bbox center,holdout?:bool,part?,features?:[{id,uv,xyz:[xyz per version]}]}]. Holdouts need independent pose. Inspect history and regressions. Map numbers view-major then revision.
        twin_state: {receipt:{report,sha256,manifest_sha256},product?,frame?} Verify files and query the exact observed state separately from the latest prior. Only use envelope_at_frame where both sides were sampled. Never treat a sampled value as live.
        twin_compare: {left:receipt,right:receipt,left_product?,right_product?,left_frame?,right_frame?,limit?} Verify both video or photo analyses and compare views. Select measurements only after confirming identity, feature and pose. Differences are diagnostics.
        video_twin: {path} or {photos:[paths]} in media root. Split product clips, motion windows, original frames, overlays, versioned DigitalTwin.json and offline Review.html. Default C01 board. Only use conditional_observations. Set print_verified and verified_plane separately on evidence. Re-run edits with {revision:local_edits_json}. Never treat projected bounds as physical dimensions.
        video: {path,limit?:12,hz?:4,roi?:[left,top,right,bottom]} normalized ROI for ranking. Read sheet via eyes_image and result.views in report. Never transfer scale across frames.
        probe: views with path and corners:[[x,y],...] for subpixel refinement, orthogonal:[family1,family2,...] for focal estimation (each family 2+ parallel segments [[x,y],[x,y]]), or marker:{id,side_mm,coplanar:true,points:[[x,y],...]} for ArUco 4x4_50.
        network: anchors:{feature:[mm,sd_mm]},readings:[{region,feature,px,sd_px}],sums?:{name:{feature:coefficient}}. Share feature IDs across rectified regions. candidate_views?:{pose:{sd_mm:{feature:sd},scale_fraction:0.01,visibility:1,seconds:30}}. goal?:{feature:coefficient}. Inspect ranked_views and residuals.
        solid: {kind:box|tri_prism|tri_pyramid|pyramid|frustum,width_mm?:AB,sigma_px?:1,initial_ratios?:{},fixed_ratios?:{},centered_apex?:bool,views:[{path,points:{A:[u,v],...},corners?:{B:[edge1,edge2]},checks?:{...},f_px?,principal?:[cx,cy]}]}. Each edge has 2+ sampled pixels. Base ABCD (triangle ABC), AB along X, C toward +Y, right-handed +Z to EFGH (tri EFG) or apex P. 4+ noncoplanar vertices per pose. Use 2+ poses with shared physical IDs. Undistorted pixels. Omit width for ratios. Read mapN, uncertainty and checks.
        axis: {views:[{id,ticks:[scalar positions],step_mm,ends:[a,b],support_mm_from_first_tick?}]}. One named feature per call.
        meridian: upright revolved profiles, views [{id,path,group?,tip:[cx,top_y,r],body:[cx,y,r],transition_y,ticks_xy?,step_mm?,support_mm_from_first_tick?}], sigma? in native px. Group only identical parts in different poses. Review flags and compare landmarks.
        gauge: plane_report from eyes plane,sigma_px,scale_sd_fraction?,gauges:[{id,kind,ids}]. distance/offset use 2 points, gap/angle two endpoint pairs, pitch ordered marks, arc/circle rim, pcd bolt centers. Conditional spread only.
        cloud: spatial_report and optional ids OR xyz or ASCII ply, units:mm only if verified, box?:[min,max],kind:plane|sphere|cylinder|section (section needs origin,normal,half_width). Segment first.
        dense: opt-in textured horizontal calibrated stereo only. views:[{path,camera,roi?},{path,camera}],R,T_mm left to right,z_mm:[near,far],disparities?:128. Not for glass. Never edit CAD."""
        return run(action, options)

    @m.tool()
    def eyes_image(report: str, layer: str = "sheet") -> Image:
        """View survey sheet or plane overlay/clean from an eyes report."""
        from eyes10 import ROOT, Path

        from video_frames import ROOT as video_root
        p = Path(report).resolve()
        if (p.parent.is_relative_to(video_root.resolve()) and p.parent.name.startswith("Twin-")
                and p.name == "evidence.json" and p.is_file()):
            import json
            from video_frames import sha
            index = json.loads((p.parent / "manifest.json").read_text("utf8"))
            if layer == "sheet":
                name = "survey.jpg"
            elif layer.startswith("map") and layer[3:].isdigit() and int(layer[3:]) > 0:
                views = [v for item in json.loads(p.read_text("utf8"))["products"]
                         for a in item["appearances"] for v in a["views"]]
                name = views[int(layer[3:])-1]["overlay"]
            else:
                raise ValueError("Choose sheet or map1 through mapN")
            image = (p.parent / name).resolve()
            if image.is_relative_to(p.parent) and image.suffix == ".jpg" and sha(image) == index.get(name):
                return Image(path=str(image))
            raise ValueError("Unknown or changed video image")
        if p.parent.parent == video_root.resolve() and layer == "sheet" and p.name == "evidence.json" and p.is_file():
            sheet = p.parent / "survey.jpg"
            if sheet.resolve().parent == p.parent:
                return Image(path=str(sheet))
        if (
            p.parent.parent != ROOT.resolve()
            or p.name != "evidence.json"
            or not p.is_file()
        ):
            raise ValueError("Unknown report")
        if layer.startswith("map") and layer[3:].isdigit():
            f = p.parent / (layer + ".png")
        else:
            f = (
                p.parent
                / {
                    "native": "native.png",
                    "sheet": "survey.jpg",
                    "overlay": "labels.png",
                    "clean": "plane.png",
                }[layer]
            )
        if f.resolve().parent != p.parent:
            raise ValueError("Bad path")
        return Image(data=f.read_bytes(), format=f.suffix[1:])
