"""Offline dimension ledger smoke tests. Uses only the Python standard library."""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

root = Path(__file__).resolve().parents[1] / "workflow/argoptes"
sys.path.insert(0, str(root / "scripts"))
from dimensions import compile_book, generate  # noqa: E402

text = (root / "SOLIDCRAFT.md").read_text(encoding="utf8")
example = text.split('    {"model":', 1)[1].split("\n\n", 1)[0]
book = json.loads('{"model":' + example)
with TemporaryDirectory() as temp:
    src = Path(temp) / "book.json"
    dst = Path(temp) / "Dimensions.html"
    book["parts"][0]["name"][0] = "</script><script>bad()</script>"
    src.write_text(json.dumps(book), encoding="utf8")
    generate(src, dst)
    html = dst.read_text(encoding="utf8")
    assert "__BOOK__" not in html and html.count("</script>") == 1
    assert "Tiếng Việt" in html and "English" in html
    try:
        generate(src, dst)
    except FileExistsError:
        pass
    else:
        raise AssertionError("Existing page overwritten")
    for bad in ("unknown", "foo()", "Width ** 3", "Width.real"):
        data = json.loads(src.read_text())
        data["parts"][0]["views"][0]["paths"][0][0][0] = bad
        try:
            compile_book(data)
        except ValueError:
            continue
        raise AssertionError(bad)
    book["parameters"]["Missing"] = 1
    try:
        compile_book(book)
    except ValueError as exc:
        assert "Missing" in str(exc)
    else:
        raise AssertionError("Incomplete dimension coverage")
print("Offline dimension tests passed")
