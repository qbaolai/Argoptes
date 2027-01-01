"""Exercise actual stdio calls. A tools/list handshake cannot catch lazy-import stalls."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from threading import Timer

import cv2 as cv
import numpy as np


def exercise(command, root):
    with tempfile.TemporaryDirectory(prefix="Argoptes stdio ") as td:
        folder = Path(td)
        im = np.full((820, 1600, 3), 233, np.uint8)
        for j in range(-51, 52):
            x = 800 + 13 * j
            height = 42 if j % 10 == 0 else 32 if j % 5 == 0 else 24
            cv.rectangle(im, (x - 2, 296), (x + 2, 296 + height), (25,) * 3, -1)
        image = folder / "ruler.png"
        image.write_bytes(cv.imencode(".png", im)[1].tobytes())
        view = {
            "path": str(image),
            "tick_mm": 0.5,
            "numbered_spans": [{"a": [280, 296], "b": [670, 296], "mm": 15}],
            "segments": [{"a": [930, 296], "b": [1190, 296]}],
        }
        env = dict(os.environ, ARGOPTES_DATA=td)
        with subprocess.Popen(
            [*command, "--mcp"],
            cwd=root,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
        ) as process:
            timer = Timer(45, process.kill)
            timer.start()

            def request(index, method, params):
                msg = {"jsonrpc": "2.0", "method": method, "params": params}
                if index is not None:
                    msg["id"] = index
                process.stdin.write((json.dumps(msg) + "\n").encode())
                process.stdin.flush()
                if index is None:
                    return None
                for line in process.stdout:
                    reply = json.loads(line)
                    if reply.get("id") == index:
                        assert "error" not in reply, reply
                        result = reply["result"]
                        assert not result.get("isError"), result
                        return result
                raise RuntimeError(f"Missing stdio response {index} or 45 s timeout")

            def call(i, action, o):
                res = request(
                    i,
                    "tools/call",
                    {
                        "name": "engineering_eyes",
                        "arguments": {"action": action, "options": o},
                    },
                )
                return res.get("structuredContent") or json.loads(
                    res["content"][0]["text"]
                )

            try:
                request(
                    1,
                    "initialize",
                    {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "Argoptes end-to-end", "version": "1"},
                    },
                )
                request(None, "notifications/initialized", {})
                demo = json.loads((root / "docs/ring/example.json").read_text("utf8"))
                batch = call(2, "pattern", demo)
                assert batch["layout_hypothesis"]["station_count"] == 8
                r = call(3, "ruler", {"views": [view], "brief_only": True})
                assert abs(r["conditional_observations"][0]["length_mm"] - 10) < 0.05
                view["tick_mm"] = 1
                bad = call(4, "ruler", {"views": [view], "brief_only": True})
                assert (
                    bad["reason"] == "SCALE_CONFLICT"
                    and not bad["conditional_observations"]
                )
                assert r == call(5, "brief", {"receipt": r["receipt"]})
            finally:
                process.stdin.close()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                timer.cancel()
    print("MCP repeated calls: pattern, ruler, conflicting pitch and receipt passed")


if __name__ == "__main__":
    project = Path(__file__).resolve().parents[1]
    exercise([sys.executable, str(project / "src/app.py")], project)
