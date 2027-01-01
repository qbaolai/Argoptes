<img src="assets/argoptes.png" width="84" alt="Argoptes third eye">

# Argoptes

**Mechanical vision for AI agents** · Windows x64 · Development preview 1.0.0-rc.19

[Previous Windows release · RC.11](https://github.com/qbaolai/Argoptes/releases/tag/v1.0.0-rc.11) · [Tiếng Việt](docs/VI.md) · [Guide](docs/GUIDE.md) · [For AI agents](AGENTS.md) · [Accuracy](docs/G01.md)

## Try a three-view measurement

The [RC.19 walkthrough](docs/RC19.md) includes an offline example with three simulated photographs. Run `./Argoptes.exe pattern docs/ring/example.json` from the extracted Windows folder. Open the returned review page to inspect the eight observed rims and a proposed pitch circle. The tool records the evidence and leaves design choices to the agent.

The preview also adds independent numbered [ruler checks](docs/SCALE.md), [planar rim measurements](docs/HOLES.md), [3D fixture measurements](docs/RIG.md) and comparison with explicit CAD dimensions. The example uses a coplanar target. A ruler lying beside a raised part cannot by itself establish the part's height.

I wanted to take a few photos of a part on my desk, give them to an AI and ask it to draw the part for me. Then came the fun part. How do I know where the AI got that 30 mm from?

That's why I made Argoptes. It gives your agent a way to look closer, measure what it can and show you the pictures and numbers behind its answer. You can open the same evidence yourself. CAD is a separate step.

## From a carpenter’s pencil to a SolidCraft model

![SolidCraft R2 model of the NicPro CP5000 pencil and clip-on holster](docs/cp5000/Preview.png)

| Pencil | Metal guide | Holster |
|---|---|---|
| ![Pencil length on a C01 board](docs/cp5000/pencil.jpg) | ![Metal guide length](docs/cp5000/guide.jpg) | ![Holster length](docs/cp5000/holster.jpg) |
| Photo 158.25 mm · CAD 157 mm | Photo 38.53 mm · CAD 40 mm | Photo 117.80 mm · CAD 109 mm |

Cyan lines mark the measured spans. Gold lines mark a 24 mm reference. The holster projects **8.80 mm longer** than the model. The parts sit above the board, and the CAD dimensions are design choices. None of these lengths has an independent physical check.

[Inspect all eight measurements](docs/cp5000/ledger.csv) · [See the bilingual dimension editor](docs/cp5000/Editor.png) · [SolidCraft workflow](workflow/argoptes/SOLIDCRAFT.md)

## Measurements from real photos

### Caliper jaws · 23.77 mm against a 24.03 mm display

![Caliper showing 24.03 mm with fitted jaw gap and scale](docs/jaw.png)

The orange line spans four nominal 24 mm squares. The cyan endpoints mark the fitted gap. At 4.448 pixels/mm the fit reads **0.26 mm low**. The earlier manual pick was 0.20 mm low. Both use the paper scale even though the jaws sit above it. [Check the endpoints and fit statistics](docs/jaw.csv).

### Eye-drop bottle · ruler only

![Detected ticks and circular openings on the ruler next to the bottle](docs/ruler-p2.jpg)

RC.11 detected **199 ticks** in this view. Across 15 nominal 10 mm spans in two photos, mean absolute deviation fell from 0.0486 to 0.0183 mm. The 3D check was less consistent. Mean disagreement in bottle diameter between views rose from 0.0287 to 0.0351 mm across the focal sweep. The reported range assumes an overhead view. The diameter remains unverified.

[Compare the 15 spans](docs/ruler-comparison.csv) · [Automatic ruler guide](docs/GUIDE.md#p2--automatic-ruler-graduations) · [RC.10 baseline](docs/bottle.csv)

### Thumb roller · 11.14 mm estimate

![Caliper roller with the measured diameter and reference endpoints](docs/roller.png)

The 70 and 200 mm marks on the beam give a 130 mm reference. We have no independent diameter measurement for the roller.

[Export measurements](docs/GUIDE.md#measure) · [Camera distance and 3D contact models](docs/GUIDE.md#p1-camera-distance-and-contact-geometry-experimental)

## Try this with your AI


1. Download the **win-x64.zip** release asset. Extract the whole folder somewhere permanent. Keep the EXE beside _internal. Double-click **Argoptes.exe** for Studio.
2. For Codex, open PowerShell in the folder containing the EXE. With Python 3.11+ run the first line to preview the changes. Run the second to install the skill and local MCP server.

~~~powershell
python tools/setup_agent.py
python tools/setup_agent.py --install
~~~

3. Restart Codex, open the extracted folder and paste this. Using another AI? See [manual MCP setup](docs/GUIDE.md#connect-a-client).

> Read AGENTS.md and the Argoptes skill. Survey docs/plate.png, inspect the middle hole and show me the edge image. Use the 0 and 50 mm marks for scale. Explain what you can tell about the hole and what would require a side view. Keep my current project intact.

You should see one circular outline. The synthetic opening is about **15.3 mm** across. Can you tell if it goes all the way through? Try asking your AI how it knows.

[Run the same example without AI](docs/GUIDE.md#first-run) · [Build from source](docs/RELEASE.md)

## From photos to CAD

![Argoptes Studio with the image workspace and calibration controls](docs/studio.png)

Start with a face-on photo and a ruler on the surface you're measuring. Add side views for steps and heights. Save one measurement to check the result later. If you've already got a model, compare STL revisions against the same view and see where the fit got worse.

On [one printed sample](docs/G01.md), the average absolute difference from caliper readings was **0.39 mm** across 11 comparisons. That's one assisted run. Please check critical dimensions before making a part.

- [Agent instructions](workflow/argoptes/SKILL.md) cover source preservation, calibration, holdouts and revision audits.
- [Full delivery](workflow/argoptes/DELIVERY.md) covers parametric SolidCraft, ISO-style drawings and a verified offline archive. Requires external CAD and drawing tools. SolidCraft is separate.
- [Build and release](docs/RELEASE.md) covers source builds and tests.

## Data and limits

Studio stores local projects under `%LOCALAPPDATA%\Argoptes\Projects`. Override with an absolute `ARGOPTES_DATA` before starting all clients. One desktop per computer on loopback port 48973. CLI actions run independently. Keep the data folder private. Only open trusted projects and use trusted MCP clients. Review summaries and original paths before sharing archives.

Previous Reality2CAD installations remain separate. Reuse original media or copy an entire trusted Projects/V8 project directory into the corresponding new folder while Studio is closed. Keep the original. Do not reuse a session key. Archived absolute paths may need reconnecting.

A single image cannot establish hidden geometry. Report scale, lens assumptions and independent checks with every dimension. Use physical measurements before fabrication.


## License

Copyright © 2026 qbaolai. Argoptes is licensed under the [GNU General Public License version 3 only](LICENSE) (`GPL-3.0-only`). Argoptes comes without warranty. Third-party components retain their own licenses. See the notices folder in the Windows package.

[Source for this Windows build](https://github.com/qbaolai/Argoptes/releases/download/v1.0.0-rc.11/Argoptes-1.0.0-rc.11-source.zip) · [Build instructions](docs/RELEASE.md)

## Donate for me

If Argoptes saved you a trip to the workshop or a couple of hours drawing parts, you can buy me a coffee via **PayPal**. Thanks!

**PayPal** · `laiquocbao222@gmail.com`

I'd love to see what you made. [Share a picture or tell me what went wrong](https://github.com/qbaolai/Argoptes/issues). Please crop out anything private.
