# Windows release checklist

Use a clean Windows x64 checkout with CPython 3.11 and Tk. From the repository root in PowerShell:

```powershell
py -3.11 -m venv .venv
$p = ".venv/Scripts/python.exe"
& $p -m pip install -r requirements.txt
& $p tools/icon.py
foreach ($test in Get-ChildItem tests/verify*.py -Exclude verify_video.py) {
    & $p $test.FullName
    if ($LASTEXITCODE) { throw $test.Name }
}
./tools/build.ps1
& $p tools/package.py
```

Run the additional rim stress test with `& $p tests/verify_holes.py --stress`. The portable test exercises the complete bundled three-view example and reopens the receipt. It also calls pattern, ruler and brief in a single MCP session.

Build replaces dist/Argoptes. Keep installations elsewhere. The versioned Python modules retain existing data contracts. app.py dispatches Studio, MCP and CLI. studio8 and panel4 implement the desktop, memory8 and audit9 manage projects and review. eyes10 and eyes11 handle stateless analysis. register10 exposes tool contracts. The two geometry suites use synthetic inputs.

For the optional video test set ARGOPTES_MEDIA to a writable media directory and run `python tests/verify_video.py`. The portable test uses isolated app data and a separate loopback port for the desktop. Append `--cli-only` to skip desktop checks. For the full test extract the ZIP into a new folder and run `python tests/portable.py "path/to/extracted/Argoptes"` with the build environment. Test tools/setup_agent.py in a disposable user profile. Try a clean Windows VM without Python for desktop and stdio, inspect high DPI layout and verify the optional SolidCraft integration separately.

Before public release, verify the GPL-3.0-only LICENSE is included, review dependency redistribution terms and required notices including native libraries, audit the staged file list, review security and sign if desired. If signing, sign before packaging and rerun tests. Publish only reviewed source to Git. Create the corresponding source archive with `git archive --format=zip --prefix=Argoptes/ -o release/Argoptes-1.0.0-rc.19-source.zip HEAD` from the clean build commit. Attach the source archive, Windows ZIP and SHA-256 to a tagged GitHub release. Keep private samples and workstation configuration out of both.
