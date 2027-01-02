# Argoptes

**Mechanical vision for AI agents.** Measure a part from photos or video, check the scale and follow a dimension back to the pixels that produced it. Studio and the agent tools run locally on Windows.

[Download Windows x64 · RC.19](https://github.com/qbaolai/Argoptes/releases/download/v1.0.0-rc.19/Argoptes-1.0.0-rc.19-win-x64.zip) · [Tiếng Việt](docs/VI.md) · [Operator guide](docs/GUIDE.md) · [Agent setup](#try-this-with-your-ai) · [Release notes](https://github.com/qbaolai/Argoptes/releases/tag/v1.0.0-rc.19)

[![Three simulated views of an eight-hole pattern, the matched centers and an illustrative CAD flange with a fitted pitch diameter of 88.003 mm](docs/workflow/pitch-circle.png)](#try-a-three-view-measurement)

Argoptes matched eight centers across [three simulated views](docs/ring/example.json) and fitted a **pitch diameter of 88.003 mm**. The flange, center bore and thickness are design choices for this illustration.

| Start with | What to inspect |
| --- | --- |
| [Three sample views](#try-a-three-view-measurement) | Match the same hole in all three images. No camera or AI required. |
| [A real photo](#measurements-from-real-photos) | Check the ruler beside an eye-drop bottle or compare a jaw measurement with the caliper display. |
| [A video](#review-a-video) | Reopen a frame and compare two appearances of a part. Requires the source build on `main`. |
| [A CAD model](#from-a-carpenters-pencil-to-a-solidcraft-model) | Compare a carpenter’s pencil and holster with their SolidCraft dimensions. |

## Try a three-view measurement

Extract the Windows ZIP and open PowerShell in the folder containing **Argoptes.exe**. This example runs offline.

~~~powershell
$r = .\Argoptes.exe pattern docs/ring/example.json | ConvertFrom-Json
Invoke-Item -LiteralPath $r.review
~~~

Pick **H1** in the report and follow **View 1**, **View 2** and **View 3**. Does each cross land on the same rim? The known pitch diameter is **88 mm**. All three images share the assumption that the rims lie in the plane of the target. [Reopen the saved measurement](docs/RC19.md).

## Start in Studio

Extract the Windows ZIP, open **Argoptes.exe** and choose **Try 3 sample views**. The app measures a simulated part locally and opens an interactive report. Your current project stays open. Use **VI** or **EN** to switch languages, even while picking points.

[![Studio showing a real measurement on an INSIZE caliper](docs/studio.png)](docs/studio.png)

In the pictured example we used the same 96 mm board reference and fitted jaw endpoints as the [caliper test](docs/rc19/jaws-board.jpg). Studio displays **23.77 mm**. The LCD shows **24.03 mm**. Choose **Compare with a known value** to pin the difference to the report without changing the scale. The board sits below the jaws.

With your own photo, choose **Add images → Set scale**. Click two marks a known distance apart or select four corners for a rectangle in the measurement plane. Use **Length** to pick the endpoints, then **Export marked image + JSON**. [See the startup screen](docs/studio-start.png) and [follow the operator guide](docs/GUIDE.md#photograph-your-own-part).

## Review a video

The **source build on `main`** includes video analysis and comparison. The **RC.19 ZIP** includes photo measurements and frame extraction. To run the newer Studio from a checkout, use PowerShell with Python 3.11 and Tk on Windows.

~~~powershell
py -3.11 -m venv .venv
$python = ".venv/Scripts/python.exe"
& $python -m pip install -r requirements.txt
& $python src/app.py --desktop
~~~

1. Choose **Video → Analyze video and photos… → Choose video…**, select a clip and click **Analyze**. Keep the scale visible in the same plane as the feature.
2. Open the offline report. Select a measurement and switch between the original frame and its overlay to check both endpoints.
3. Review the proposed matches. Save corrections as a new revision. To compare two captures, choose **Compare…** and open the two `evidence.json` files.

[![Offline video review in Vietnamese with two observed lengths, the marked frame 15 and a strip of five frames](docs/workflow/video-review.png)](docs/workflow/video-review.png)

**What changed?** In this [simulated clip](https://github.com/qbaolai/Argoptes/blob/afdcf5c1ba51e6e22034b81e9262d725f9db1059/tests/verify_twin_compare.py#L102-L109), the same tagged part measures **75.03 mm** in one appearance and **87.04 mm** in the next. The difference is **12.01 mm**. The part leaves the frame between observations, so its continuous travel and mechanical stops remain unknown.

<details>
<summary>Video benchmark, agent commands and limits</summary>

Across 24 simulated sessions with tagged planar gauges, the source build separated 96 of 96 appearances. It reported 824 of 840 eligible dimensions within 0.50 mm and withheld 16. All 60 frames without a scale stayed unmeasured in millimeters. The real 4K clip has no independent physical measurements.

Agents can use `video_twin` to create a report, `twin_state` to inspect a frame and `twin_compare` to compare two captures. Confirm identity before combining observations.

[Video guide and benchmark tables (Vietnamese)](docs/VIDEO.md) · [Motion tests](docs/VIDEO_MOTION.md) · [Geometry checks](docs/VIDEO_METRIC.md)

</details>

## Measurements from real photos

### Eye-drop bottle · what can the ruler tell us?

<a href="docs/rc19/ruler-2.jpg"><img src="docs/rc19/ruler-2.jpg" width="35%" alt="Photo 2 with a horizontal ruler, two numbered intervals and a 10.026 mm reading"></a>
<a href="docs/rc19/ruler-3.jpg"><img src="docs/rc19/ruler-3.jpg" width="62%" alt="Photo 3 with a vertical ruler, two numbered intervals and a 9.994 mm reading"></a>

We marked two separate 20 mm intervals using the printed numbers. Argoptes detected the ticks, inferred an effective **0.5 mm** pitch from the first interval and checked it against the second. Click the images to inspect the green controls and the cyan target on the same graduated edge.

| Photo | Detected ticks | 20 mm check | Separate 10 mm target |
|---|---:|---:|---:|
| 2 · horizontal | 202 | 20.058 mm | 10.026 mm |
| 3 · vertical | 199 | 20.027 mm | 9.994 mm |

These readings reproduce the [RC.11 results](docs/ruler-comparison.csv). The new checks withheld all four trials with deliberately wrong tick pitches. One stopped before a report was created. The numbered spans share the same ruler, so they cannot verify its physical accuracy.

**The bottle diameter remains unresolved.** In [photo 2](docs/rc19/bottle-2.jpg) and [photo 3](docs/rc19/bottle-3.jpg), the diameter ranges show how assumed camera geometry changes the answer. The two-view sweep was unchanged. For a usable diameter, measure it directly or add [height references](docs/RC19.md#rc17--known-height-step-without-exif) in a suitable setup.

[Inspect the readings and endpoints](docs/rc19/measurements.csv) · [Use your own ruler](docs/SCALE.md)

<details>
<summary>Earlier ruler baseline</summary>

From RC.10 to RC.11, mean absolute deviation across [15 nominal 10 mm spans](docs/ruler-comparison.csv) fell from 0.0486 to 0.0183 mm. Mean disagreement between views on bottle diameter rose from 0.0287 to 0.0351 mm across the assumed focal lengths. [See the earlier overlay](docs/ruler-p2.jpg) and [RC.10 sweep](docs/bottle.csv).

</details>

### Caliper · why a better scale fit can give a worse answer

| Four 24 mm squares on paper | Four spans on the caliper beam |
|---|---|
| ![Photo 13 with paper reference and cyan jaw endpoints](docs/rc19/jaws-board.jpg) | ![Photo 13 with beam references and the same cyan endpoints](docs/rc19/jaws-rail.jpg) |
| **23.767 mm** · 0.263 mm low | **23.704 mm** · 0.326 mm low |

The display reads **24.03 mm**. Both runs use the same jaw edges and require review. The earlier manual pick was 0.20 mm low. A separate full-board calibration failed its check with a 3.30 px residual.

In a separate experiment we fitted seven beam graduations and reserved six for testing. A projective model cut mean absolute error **along the beam** from 0.040 to 0.013 mm. Applying it at the jaws made the gap estimate worse, from 23.594 to 23.530 mm. The jaws are about 222 pixels off that line, and one projects beyond the calibrated span. Use this as a warning against transferring a one-axis scale across the image.

[Compare the runs](docs/rc19/measurements.csv) · [Earlier fit image](docs/jaw.png) · [Fit statistics](docs/jaw.csv) · [Calibration tests and limits](docs/RC19.md#test-record)

The CSV uses pixel coordinates in the original images. The previews are reduced for display. Extra decimal places let you compare the fits and do not establish physical accuracy.

### Thumb roller · 11.14 mm estimate

![Caliper roller with the measured diameter and reference endpoints](docs/roller.png)

The 70 and 200 mm marks on the beam give a 130 mm reference. We have no independent diameter measurement for the roller.

[Export measurements](docs/GUIDE.md#measure) · [Camera distance and 3D contact models](docs/GUIDE.md#p1-camera-distance-and-contact-geometry-experimental)

## From a carpenter’s pencil to a SolidCraft model

![SolidCraft R2 model of the NicPro CP5000 pencil and clip-on holster](docs/cp5000/Preview.png)

| Pencil | Metal guide | Holster |
|---|---|---|
| ![Pencil length on a C01 board](docs/cp5000/pencil.jpg) | ![Metal guide length](docs/cp5000/guide.jpg) | ![Holster length](docs/cp5000/holster.jpg) |
| Photo 158.25 mm · CAD 157 mm | Photo 38.53 mm · CAD 40 mm | Photo 117.80 mm · CAD 109 mm |

Cyan lines mark the measured spans. Gold lines mark a 24 mm reference. The holster projects **8.80 mm longer** than the model. The parts sit above the board, and the CAD dimensions are design choices. None of these lengths has an independent physical check.

[Inspect all eight measurements](docs/cp5000/ledger.csv) · [See the bilingual dimension editor](docs/cp5000/Editor.png) · [SolidCraft workflow](workflow/argoptes/SOLIDCRAFT.md)

## Try this with your AI


1. Download the **win-x64.zip** release asset. Extract the whole folder somewhere permanent. Keep the EXE beside _internal. Double-click **Argoptes.exe** for Studio.
2. For Codex, open PowerShell in the folder containing the EXE. With Python 3.11+ run the first line to preview the changes. Run the second to install the skill and local MCP server.

~~~powershell
python tools/setup_agent.py
python tools/setup_agent.py --install
~~~

3. If an integration already exists, the installer stops without replacing it. Check your existing skill and server path before updating.
4. Restart Codex, open the extracted folder and paste this. Using another AI? See [manual MCP setup](docs/GUIDE.md#connect-a-client).

> Read AGENTS.md and the Argoptes skill. Survey docs/plate.png, inspect the middle hole and show me the edge image. Use the 0 and 50 mm marks for scale. Explain what you can tell about the hole and what would require a side view. Keep my current project intact.

You should see one circular outline. The synthetic opening is about **15.3 mm** across. Can you tell if it goes all the way through? Try asking your AI how it knows.

[Run the same example without AI](docs/GUIDE.md#first-run) · [Build from source](docs/RELEASE.md)

## From photos to CAD

**RC.19 checks on Windows** · 27 non-video test scripts, the separate video smoke test and 250 additional simulated rim trials passed. Twelve offline report cases cover all eight managed analysis actions. Ten real-photo replays preserved the measurements and overlay hashes. [Read the test record and its limits](docs/RC19.md#test-record).

Start with a face-on photo and a ruler on the surface you're measuring. Add side views for steps and heights. Save one measurement to check the result later. If you've already got a model, compare STL revisions against the same view and see where the fit got worse.

On [one printed sample](docs/G01.md), the average absolute difference from caliper readings was **0.39 mm** across 11 comparisons. That's one assisted run. Please check critical dimensions before making a part.

- [Planar measurements](docs/HOLES.md) use a checked target or measured XY controls. [3D measurements](docs/RIG.md) require known landmarks at different depths.
- [Agent instructions](workflow/argoptes/SKILL.md) cover source preservation, calibration, holdouts and revision audits.
- [Full delivery](workflow/argoptes/DELIVERY.md) covers parametric SolidCraft, ISO-style drawings and a verified offline archive. Requires external CAD and drawing tools. SolidCraft is separate.
- [Build and release](docs/RELEASE.md) covers source builds and tests.

## Data and limits

Studio stores local projects under `%LOCALAPPDATA%\Argoptes\Projects`. Override with an absolute `ARGOPTES_DATA` before starting all clients. One desktop per computer on loopback port 48973. CLI actions run independently. Keep the data folder private. Only open trusted projects and use trusted MCP clients. Review summaries and original paths before sharing archives.

Previous Reality2CAD installations remain separate. Reuse original media or copy an entire trusted Projects/V8 project directory into the corresponding new folder while Studio is closed. Keep the original. Do not reuse a session key. Archived absolute paths may need reconnecting.

A single image cannot establish hidden geometry. Report scale, lens assumptions and independent checks with every dimension. Use physical measurements before fabrication.


## License

Copyright © 2026 qbaolai. Argoptes is licensed under the [GNU General Public License version 3 only](LICENSE) (`GPL-3.0-only`). Argoptes comes without warranty. Third-party components retain their own licenses. See the notices folder in the Windows package.

[Source for this Windows build](https://github.com/qbaolai/Argoptes/releases/download/v1.0.0-rc.19/Argoptes-1.0.0-rc.19-source.zip) · [Build instructions](docs/RELEASE.md)

## Donate for me

If Argoptes saved you a trip to the workshop or a couple of hours drawing parts, you can buy me a coffee via **PayPal**. Thanks!

**PayPal** · `laiquocbao222@gmail.com`

I'd love to see what you made. [Share a picture or tell me what went wrong](https://github.com/qbaolai/Argoptes/issues). Please crop out anything private.
