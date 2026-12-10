"""Which of a repository's files the task generator shows the model.

The code the repository's own tests run (tasks.generate.coverage), the most-run files
first: a task there can keep the suite green and still be checked by running code,
and code no test touches (release scripts, docs config, examples) drops out without
any list of folder names. Test files themselves are never shown.

Files are shown whole, because the task's patches are built from the shown text,
within a budget that fits the model's context; when no file fits, the richest single
file up to SINGLE_MAX is shown alone (a library written as one big module).

Without coverage (tracing failed, or the tests only run the code in a subprocess),
every file but the tests is ranked by its number of functions.
"""

import ast
import subprocess
from pathlib import Path

BUDGET = 48_000        # characters of source per prompt, about 12k tokens
# One file alone, when nothing fits BUDGET: ~34k tokens, plus the 16k-token answer and the
# prompt, stays inside the 64k-token context the agents' model is served with.
SINGLE_MAX = 120_000


def _is_test(path: str) -> bool:
    """pytest's default test-file naming, plus conftest.py."""
    name = Path(path).name
    return name == "conftest.py" or name.startswith("test_") or name.endswith("_test.py")


def _count_functions(source: str) -> int:
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return 0
    return sum(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) for n in ast.walk(tree))


def _rank(repo_dir: Path, paths: list[str], covered: dict[str, int], single_max: int) -> list[tuple]:
    """(-functions run, -functions, path, source) of usable files, best first."""
    ranked = []
    for path in paths:
        source = (repo_dir / path).read_text(errors="replace")
        if (n := _count_functions(source)) and len(source) <= single_max:
            ranked.append((-covered.get(path, 0), -n, path, source))
    return sorted(ranked)


def _choose(ranked: list[tuple], budget: int) -> dict[str, str]:
    """Best files that fit `budget` together; else the best one alone (it may exceed it)."""
    chosen, used = {}, 0
    for *_, path, source in ranked:
        if used + len(source) <= budget:
            chosen[path], used = source, used + len(source)
    return chosen or {path: source for *_, path, source in ranked[:1]}


def load_source_files(repo_dir: Path, budget: int = BUDGET, single_max: int = SINGLE_MAX,
                      covered: dict[str, int] | None = None, tests: set[str] = frozenset()) -> dict[str, str]:
    """{path: source} of the git-tracked Python files to show the model, best first; {} if none.
    `covered` ({file: functions the tests ran}) and `tests` (files pytest collected) come from
    tasks.generate.coverage.
    >>> # load_source_files(Path("/tmp/repo"), covered={"pkg/core.py": 3}, tests={"tests/test_core.py"})
    >>> # {'pkg/core.py': 'def a(): ...'}
    """
    listed = subprocess.run(["git", "-C", str(repo_dir), "ls-files", "*.py"],
                            capture_output=True, text=True, check=True).stdout.split()
    code = [p for p in listed if p not in tests and not _is_test(p)]
    # Tests that ran only themselves (e.g. they call the code in a subprocess) say nothing.
    ran = [p for p in code if (covered or {}).get(p)]
    return _choose(_rank(repo_dir, ran or code, covered or {}, single_max), budget)
