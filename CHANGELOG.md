# 1.0.0-rc.19 · Windows preview

- Studio now guides point selection in Vietnamese and English, switches languages in place, previews measurements and keeps zoom centred on the pointer. Compare a length against an independent value and pin the discrepancy.
- Run a three-view offline example without replacing your project. Review the photos, endpoints and reasons a measurement was withheld in the bilingual report.
- The [gallery](docs/rc19/measurements.csv) now includes annotated bottle and caliper examples, checks with incorrect ruler pitches and the remaining depth and off-axis limitations.

- RC.12 checks numbered ruler intervals, competing rows and weak halfway graduations.
- RC.13 fits circular rims in metric plane coordinates and saves the contributing edge pixels.
- RC.14 estimates 3D landmark distances with a measured fixture and unknown cameras.
- RC.15 adds scoped agent summaries, local receipts, review pages and goal-aware view ranking.
- RC.16 checks explicit nominal distances and centers against verified observations.
- RC.17 estimates cylinder diameter with two known reference heights and a separate intermediate check.
- RC.18 combines repeated rims and tests a regular bolt-circle hypothesis.
- RC.19 detects the eight-marker target and processes multiple views in one command. Load the native signal processing libraries before MCP starts listening to prevent a Windows stall on the first ruler analysis. The [example and regression record](docs/RC19.md) include observed failures and validation limits.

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
