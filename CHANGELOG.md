# 1.0.0-rc.11 · Automatic ruler measurements and SolidCraft workflow

- Detect ruler graduations, check the pitch fit and export annotated photos and residuals.
- Test conditional perspective in rangefit and retain rejected projections for review.
- Include the SolidCraft workflow, offline bilingual dimension generator and real CP5000 measurements.
- Ruler span deviation improved in the bottle test. Inter-view diameter and length agreement worsened. See the guide for limitations.

# 1.0.0-rc.10 · Camera distance and support geometry

- Added selfcal and rangefit to the CLI and agent tools. Both export annotated maps and keep weak fits under review.
- Added reference consensus, cylinder contact fitting and focal sensitivity profiles.
- Published real measurements and CSV examples. The jaw fit missed the display by 0.26 mm. The bottle diameter remains unresolved.

# 1.0.0-rc.9 · Local validation candidate

- RC.6 adds subpixel edge profiles and robust gap, circle and ellipse fitting with residual exports.
- RC.7 back-projects fitted endpoints onto known parallel planes using a calibrated lens, board anchors and separate checks.
- RC.8 jointly refines rigid camera poses and shared points. Rejected tracks and holdout regressions remain visible.
- RC.9 compares CAD revisions against baseline, selects on fitting views and checks that choice on reserved views. No automatic CAD edits.
- Not a stable release. In one caliper photo, edge refinement increased the absolute discrepancy from 0.20 to 0.26 mm. See docs/GUIDE.md.

# 1.0.0-rc.5 · Measurement evidence

- Export annotated point pairs, a scale reference and CSV from CLI and MCP.
- Check measurement images and CSV against saved hashes during delivery.
- Review two real caliper examples on GitHub.

# 1.0.0-rc.4 · Public preview

- Try the three-hole plate in Studio, with Codex or from PowerShell.
- Compare the included edge tile and G01 caliper results.
- Set ARGOPTES_MEDIA to choose the video input folder.
- Windows x64 only. Studio uses loopback port 48973. CAD tools are separate.
