"""Compile a dimension ledger into one offline HTML file with no code evaluation."""
import ast
import json
import math
import re
import sys
from pathlib import Path


def compile_book(book):
    params = book["parameters"]
    used = set()

    def number(x):
        if type(x) not in (int, float) or not math.isfinite(x):
            raise ValueError("Expected a finite number")
        return x

    def expr(node):
        if isinstance(node, ast.Constant):
            return number(node.value)
        if isinstance(node, ast.Name) and node.id in params:
            return node.id
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return ["-", 0, expr(node.operand)]
        if isinstance(node, ast.BinOp):
            ops = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/"}
            if type(node.op) in ops:
                return [ops[type(node.op)], expr(node.left), expr(node.right)]
        raise ValueError("Only parameters, numbers and + - * / are supported")

    def scalar(v):
        return expr(ast.parse(v, mode="eval").body) if isinstance(v, str) else number(v)

    def point(p):
        x, y = p
        return [scalar(x), scalar(y)]

    for key, val in params.items():
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", key):
            raise ValueError(key)
        number(val)
    for part in book["parts"]:
        for view in part["views"]:
            view["paths"] = [[point(p) for p in path] for path in view["paths"]]
            view["circles"] = [
                [point(p), scalar(r)] for p, r in view.get("circles", [])
            ]
            for dim in view["dimensions"]:
                key, axis, a, b = dim
                if key not in params or axis not in ("x", "y"):
                    raise ValueError(key)
                used.add(key)
                dim[2:] = point(a), point(b)
    if set(params) != used:
        raise ValueError(f"Missing dimension lines: {set(params) - used}")
    return book


def generate(src, dest):
    book = compile_book(json.loads(src.read_text(encoding="utf-8-sig")))
    data = json.dumps(book, allow_nan=False).replace("<", r"\u003c")
    template = Path(__file__).with_name("dimensions.html").read_text(encoding="utf-8")
    with dest.open("x", encoding="utf-8") as f:
        f.write(template.replace("__BOOK__", data))


if __name__ == "__main__":
    generate(Path(sys.argv[1]), Path(sys.argv[2]))
