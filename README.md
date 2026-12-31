<img src="assets/argoptes.png" width="84" alt="Argoptes third eye">

# Argoptes

**Mechanical vision for AI agents** · Windows x64 · Public preview 1.0.0-rc.10

[Download for Windows](https://github.com/qbaolai/Argoptes/releases/tag/v1.0.0-rc.10) · [Tiếng Việt](docs/VI.md) · [Guide](docs/GUIDE.md) · [For AI agents](AGENTS.md) · [Accuracy](docs/G01.md)

I wanted to take a few photos of a part on my desk, give them to an AI and ask it to draw the part for me. Then came the fun part. How do I know where the AI got that 30 mm from?

That's why I made Argoptes. It gives your agent a way to look closer, measure what it can and show you the pictures and numbers behind its answer. You can open the same evidence yourself. CAD is a separate step.

## Measurements from real photos

### Caliper jaws · 23.77 mm against a 24.03 mm display

![Caliper showing 24.03 mm with fitted jaw gap and scale](docs/jaw.png)

The orange line spans four nominal 24 mm squares. The cyan endpoints mark the fitted gap. At 4.448 pixels/mm the fit reads **0.26 mm low**. The earlier manual pick was 0.20 mm low. Both use the paper scale even though the jaws sit above it. [Check the endpoints and fit statistics](docs/jaw.csv).

### Eye-drop bottle · ruler only

![Eye-drop bottle beside a ruler with sampled edges, end lines and conditional diameter](docs/bottle.jpg)

The ruler gives **28.83 pixels/mm** in this view. We marked ruler segments and sampled both sides of the bottle. With no camera distance supplied, the estimated diameter ranges from **21.48 to 26.17 mm** across the assumed focal lengths. The two shots have nearly the same magnification, so Argoptes withheld a single diameter.

[Inspect all 81 scenarios](docs/bottle.csv). The photo is view 2. The sweep assumes a nearly overhead camera, a circular barrel resting on the support and ruler marks at support level. These bounds describe sensitivity to the chosen assumptions. The actual diameter remains unverified.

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

[Source for this Windows build](https://github.com/qbaolai/Argoptes/releases/download/v1.0.0-rc.10/Argoptes-1.0.0-rc.10-source.zip) · [Build instructions](docs/RELEASE.md)

## Donate for me

If Argoptes saved you a trip to the workshop or a couple of hours drawing parts, you can buy me a coffee via **PayPal**. Thanks!

**PayPal** · `laiquocbao222@gmail.com`

I'd love to see what you made. [Share a picture or tell me what went wrong](https://github.com/qbaolai/Argoptes/issues). Please crop out anything private.
