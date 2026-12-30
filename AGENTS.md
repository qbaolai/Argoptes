# Argoptes agent entry point

For physical observations, image measurements and photo-to-CAD tasks read workflow/argoptes/SKILL.md. For complete physical reconstruction also read workflow/argoptes/DELIVERY.md before modeling. Preserve narrower user requests. Use docs/GUIDE.md for CLI and MCP examples. Keep decisions with the agent. Report estimates, missing independent checks and regressions.

For code changes use docs/RELEASE.md. Never add local projects, user media, credentials, agent settings or generated builds to source control.
## First task for an AI agent

Read [the workflow](workflow/argoptes/SKILL.md). Check tools available in this session. If MCP is missing, use the extracted executable with --schema and the [tested example](docs/GUIDE.md#first-run). For a source-only checkout use Python 3.11, requirements.txt and `python src/eyes_cli.py survey survey.json`. Resolve paths on the machine running the tool. A GitHub URL alone does not grant file access.

For a smoke test, survey docs/plate.png and inspect middle using the guide coordinates. Open the sheet. Return the report path, image, scale calculation and unknown depth. Never reuse sample coordinates for another photo. Do not install integrations, activate cameras or upload files just to test the example.
