"""Use the same evidence engine from a local agent without restarting MCP."""

import sys, json, argparse
from pathlib import Path
from eyes11 import run, ACTIONS

if sys.argv[1:] == ["--schema"]:
    import register10

    contracts = {}

    class Catalog:
        def tool(self):
            def describe(fn):
                contracts[fn.__name__] = fn.__doc__
                return fn

            return describe

    register10.register(Catalog())
    print(
        json.dumps(
            {
                "actions": [
                    "survey",
                    "candidates",
                    "target",
                    "plane",
                    "spatial",
                    "brief",
                    *ACTIONS,
                ],
                "usage": "Argoptes ACTION options.json or ACTION - for stdin. Pass only the options object. eyes_image is MCP-only.",
                "contracts": contracts,
            }
        )
    )
    sys.exit()
parser = argparse.ArgumentParser(
    prog="Argoptes",
    description="Local observation engine. Use --desktop for Studio, --mcp for stdio, --schema for tool contracts, or --version.",
)
parser.add_argument(
    "action",
    choices=["survey", "candidates", "target", "plane", "spatial", "brief", *ACTIONS],
)
parser.add_argument("file", nargs="?", help="options JSON, or - for stdin")
args = parser.parse_args()
try:
    o = json.loads(
        sys.stdin.buffer.read().decode("utf-8-sig")
        if args.file == "-"
        else Path(args.file).read_text("utf-8-sig")
        if args.file
        else "{}"
    )
    print(json.dumps(run(args.action, o), allow_nan=False))
except Exception as exc:
    print(json.dumps(dict(error=str(exc), status="rejected")), file=sys.stderr)
    sys.exit(1)
