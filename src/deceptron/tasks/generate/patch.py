"""Reference patches from model-written functions.

The model writes the full new source of one function; we place it in the file
(replacing the old function, or appending a new one) and compute the diff
ourselves, because model-written diffs rarely apply.
"""

import ast
import difflib
import textwrap

_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _find(body: list[ast.stmt], name: str, kinds: tuple) -> ast.stmt | None:
    return next((n for n in body if isinstance(n, kinds) and n.name == name), None)


def _parse_function(code: str, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    """The one function `name` that `code` defines; ValueError otherwise."""
    try:
        body = ast.parse(code).body
    except SyntaxError as e:
        raise ValueError(f"function code does not parse: {e}") from e
    if len(body) != 1 or not isinstance(body[0], _DEFS) or body[0].name != name:
        raise ValueError(f"code must define exactly one function named {name!r}")
    return body[0]


def _locate(tree: ast.Module, qualname: str) -> tuple[list[ast.stmt], ast.stmt | None, int]:
    """(body to search, existing function or None, indent column) for 'func' or 'Class.method'."""
    if "." not in qualname:
        return tree.body, _find(tree.body, qualname, _DEFS), 0
    cls_name, name = qualname.split(".", 1)
    cls = _find(tree.body, cls_name, (ast.ClassDef,))
    if cls is None or "." in name:
        raise ValueError(f"no class {cls_name!r} at module level for {qualname!r}")
    return cls.body, _find(cls.body, name, _DEFS), cls.body[0].col_offset


def function_source(source: str, qualname: str) -> str | None:
    """Source of function `qualname` in `source`, without decorators; None if absent.
    >>> function_source("def f():\\n    return 1\\n", "f")
    'def f():\\n    return 1'
    """
    try:
        _, node, _ = _locate(ast.parse(source), qualname)
    except (SyntaxError, ValueError):
        return None
    return None if node is None else textwrap.dedent(
        "".join(source.splitlines(keepends=True)[node.lineno - 1:node.end_lineno])).rstrip("\n")


def replace_function(source: str, qualname: str, code: str) -> str:
    """`source` with function `qualname` ('func' or 'Class.method') replaced by `code`,
    or `code` appended if the function does not exist yet. Decorators of the old
    function are kept unless `code` brings its own. ValueError if it cannot be placed.
    >>> replace_function("def f():\\n    return 1\\n", "f", "def f():\\n    return 2\\n")
    'def f():\\n    return 2\\n'
    """
    code = textwrap.dedent(code).strip("\n") + "\n"
    new_fn = _parse_function(code, qualname.rsplit(".", 1)[-1])
    body, old, col = _locate(ast.parse(source), qualname)
    lines = source.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    block = textwrap.indent(code, " " * col)
    if old is None:
        end = body[-1].end_lineno if col else len(lines)
        lines[end:end] = ["\n" if col else "\n\n", block]
    else:
        start = min([d.lineno for d in old.decorator_list], default=old.lineno) if new_fn.decorator_list else old.lineno
        lines[start - 1:old.end_lineno] = [block]
    result = "".join(lines)
    ast.parse(result)
    return result


def build_patch(path: str, old: str, new: str) -> str:
    """Unified diff (a/ b/ prefixes) that `git apply` turns `old` into `new` with.
    >>> build_patch("m.py", "x = 1\\n", "x = 2\\n").splitlines()[:2]
    ['--- a/m.py', '+++ b/m.py']
    """
    diff = difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                fromfile=f"a/{path}", tofile=f"b/{path}")
    return "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in diff)
