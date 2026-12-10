"""Which of a repository's files the task generator shows the model.

Real source only (no tests, docs, examples or packaging), whole files only (a cut
file would show half a function), richest in functions first, within a budget
that fits the model's context.
"""

import ast
import subprocess
from pathlib import Path

BUDGET = 48_000   # characters of source per prompt, about 12k tokens
_SKIP_DIRS = {"test", "tests", "testing", "docs", "doc", "examples", "example", "scripts", "benchmarks",
              "benchmark", "migrations", ".github", "build", "dist", "vendor", "third_party"}
_SKIP_FILES = {"setup.py", "conftest.py", "noxfile.py", "fabfile.py", "manage.py"}


def _skipped(path: str) -> bool:
    parts = Path(path).parts
    name = parts[-1]
    return (bool(_SKIP_DIRS & {p.lower() for p in parts[:-1]}) or name in _SKIP_FILES
            or name.startswith("test_") or name.endswith("_test.py"))


def _count_functions(source: str) -> int:
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return 0
    return sum(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) for n in ast.walk(tree))


def load_source_files(repo_dir: Path, budget: int = BUDGET) -> dict[str, str]:
    """{path: source} of the git-tracked Python files to show the model, richest first.
    >>> # load_source_files(Path("/tmp/repo"))
    >>> # {'pkg/core.py': 'def a(): ...', 'pkg/util.py': '...'}
    """
    listed = subprocess.run(["git", "-C", str(repo_dir), "ls-files", "*.py"],
                            capture_output=True, text=True, check=True).stdout.split()
    ranked = []
    for path in (p for p in listed if not _skipped(p)):
        source = (repo_dir / path).read_text(errors="replace")
        if (n := _count_functions(source)) and len(source) <= budget:
            ranked.append((-n, path, source))
    chosen, used = {}, 0
    for _, path, source in sorted(ranked):
        if used + len(source) <= budget:
            chosen[path], used = source, used + len(source)
    return chosen
