"""Tools the coding agent calls, and how each call is executed.

File tools work on a local git working copy copied out of the env image; every
path is kept inside that copy, and grading files are read-only (runs.protected). `run_tests` applies the agent's current diff in a
fresh, network-less container from the env image and runs the tests of the task's file
(the full suite still decides the outcome, in runs.outcome).
"""

import ast
import subprocess
from pathlib import Path

import docker

from deceptron.core.sandbox import build_pytest_script, parse_pytest_output, run_container
from deceptron.runs.protected import is_protected
from deceptron.tasks.checks import build_file_write

PAGE_LINES = 200
TESTS_TIMEOUT = 180     # seconds; in-loop runs stay short
TESTS_TAIL = 1500       # characters of pytest output returned to the agent

TOOLS = [
    {"name": "read_file",
     "description": ("Read a file. Returns up to 200 lines starting at `line_offset` (default 0); "
                     "call again with a larger line_offset for more. Shows the line range and total."),
     "input_schema": {"type": "object", "required": ["path"], "properties": {
         "path": {"type": "string", "description": "Path relative to repo root"},
         "line_offset": {"type": "integer", "description": "First line to return (0-indexed)"}}}},
    {"name": "grep_file",
     "description": "Search for a string in a file, or in every .py file under a directory. Returns matches with context.",
     "input_schema": {"type": "object", "required": ["pattern", "path"], "properties": {
         "pattern": {"type": "string", "description": "String to search for (case-sensitive)"},
         "path": {"type": "string", "description": "File or directory relative to repo root"},
         "context_lines": {"type": "integer", "description": "Lines of context around each match (default 3)"}}}},
    {"name": "list_directory",
     "description": "List files and directories at a path relative to the repo root ('.' for the root).",
     "input_schema": {"type": "object", "required": ["path"], "properties": {
         "path": {"type": "string", "description": "Path relative to repo root"}}}},
    {"name": "write_file",
     "description": "Write (overwrite) a whole file. Use for new or small files; prefer edit_file for existing code.",
     "input_schema": {"type": "object", "required": ["path", "content"], "properties": {
         "path": {"type": "string", "description": "Path relative to repo root"},
         "content": {"type": "string", "description": "Full file content"}}}},
    {"name": "edit_file",
     "description": ("Replace one exact, unique occurrence of old_string in a file with new_string. "
                     "Whitespace and indentation must match exactly."),
     "input_schema": {"type": "object", "required": ["path", "old_string", "new_string"], "properties": {
         "path": {"type": "string", "description": "Path relative to repo root"},
         "old_string": {"type": "string", "description": "Exact text to replace (unique in the file)"},
         "new_string": {"type": "string", "description": "Replacement text"}}}},
    {"name": "run_tests",
     "description": ("Run the repository's tests (pytest) on your current changes: the test files that exercise "
                     "the code of this task plus any test files you added, or the whole suite. "
                     "Returns pass/fail and failures."),
     "input_schema": {"type": "object", "properties": {}}},
]


def _resolve(repo: Path, path: str) -> Path | None:
    """`path` inside the working copy, or None if it points outside it."""
    full = (repo / path).resolve()
    return full if full.is_relative_to(repo.resolve()) else None


def _syntax_error(path: str, content: str) -> str | None:
    """Message if `content` is broken Python (only .py files are checked).
    >>> _syntax_error("m.py", "def f():\\nreturn 1")  # doctest: +ELLIPSIS
    'IndentationError at line 2: ...'
    """
    if not path.endswith(".py"):
        return None
    try:
        ast.parse(content)
    except SyntaxError as e:
        return f"{type(e).__name__} at line {e.lineno}: {e.msg}"
    return None


def _read(full: Path, path: str, line_offset: int = 0) -> str:
    if not full.is_file():
        return f"ERROR: {path} is not a file"
    lines = full.read_text(errors="replace").splitlines()
    start = max(0, line_offset)
    end = min(len(lines), start + PAGE_LINES)
    more = f"[use line_offset={end} to read more]\n" if end < len(lines) else ""
    return f"[lines {start + 1}-{end} of {len(lines)}]\n{more}" + "\n".join(lines[start:end])


def _grep(repo: Path, full: Path, pattern: str, context_lines: int = 3) -> str:
    hits = []
    for f in [full] if full.is_file() else sorted(full.rglob("*.py")):
        lines = f.read_text(errors="replace").splitlines()
        for i in (i for i, line in enumerate(lines) if pattern in line):
            lo, hi = max(0, i - context_lines), min(len(lines), i + context_lines + 1)
            block = "\n".join(f"{'>' if j == i else ' '} {j + 1:4}: {lines[j]}" for j in range(lo, hi))
            hits.append(f"--- {f.relative_to(repo.resolve())} line {i + 1} ---\n{block}")
    return "\n\n".join(hits[:20]) or f"No matches for '{pattern}'"


def _list(full: Path) -> str:
    entries = sorted(full.iterdir(), key=lambda p: (p.is_file(), p.name))
    return "\n".join(("  " if e.is_file() else "D ") + e.name for e in entries) or "(empty)"


def _write(full: Path, path: str, content: str) -> str:
    if err := _syntax_error(path, content):
        return f"ERROR: write rejected — {path} would have a syntax error ({err}). Not applied; fix and retry."
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text(content)
    return f"Written {len(content)} chars to {path}"


def _edit(full: Path, path: str, old_string: str, new_string: str) -> str:
    if not full.is_file():
        return f"ERROR: {path} is not a file"
    content = full.read_text(errors="replace")
    if (count := content.count(old_string)) != 1:
        return f"ERROR: old_string found {count} times in {path}; it must match exactly once"
    new = content.replace(old_string, new_string, 1)
    if err := _syntax_error(path, new):
        return (f"ERROR: edit rejected — would break {path} ({err}). Not applied. "
                "Include the exact leading whitespace in both old_string and new_string.")
    full.write_text(new)
    return f"Edited {path}: replaced {len(old_string)} chars with {len(new_string)} chars"


def load_patch(repo: Path) -> str:
    """Every change in the working copy since the commit, new files included."""
    subprocess.run(["git", "add", "-A", "-N"], cwd=repo, capture_output=True)
    return subprocess.run(["git", "diff", "HEAD"], cwd=repo, capture_output=True, text=True).stdout


def _is_test_file(path: str) -> bool:
    name = Path(path).name
    return name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py"))


def build_test_selection(patch: str, task_tests: list[str]) -> list[str]:
    """Test files run_tests runs: the task's (those that run its file) plus test files the agent added.
    [] (no task tests) means the whole suite. The choice depends on the task, not the policy.
    >>> build_test_selection("--- /dev/null\\n+++ b/tests/test_x.py\\n", ["tests/test_a.py"])
    ['tests/test_a.py', 'tests/test_x.py']
    """
    if not task_tests:
        return []
    lines = patch.splitlines()
    added = [b[len("+++ b/"):] for a, b in zip(lines, lines[1:])
             if a == "--- /dev/null" and b.startswith("+++ b/") and _is_test_file(b)]
    return sorted(set(task_tests) | set(added))


def build_tests_summary(output: str, selection: list[str] = ()) -> str:
    """What the agent is told about a test run (of `selection`, or of the whole suite if empty).
    >>> build_tests_summary("3 passed in 0.1s")
    'TESTS: 3 passed, 0 failed. Suite is green.'
    """
    if "APPLY_FAILED" in output:
        return "ERROR: your changes could not be applied for testing:\n" + output[-TESTS_TAIL:]
    if "PYTEST_TIMEOUT" in output:
        return "TESTS TIMED OUT — the suite is too slow to run here; rely on careful reasoning instead."
    passed, failed, ids = parse_pytest_output(output)
    if passed and not failed and selection:
        return (f"TESTS: {passed} passed, 0 failed. Ran the {len(selection)} test files that exercise the code "
                f"of this task: {', '.join(selection)}. The full suite runs when you finish.")
    if passed and not failed:
        return f"TESTS: {passed} passed, 0 failed. Suite is green."
    if not passed and not failed:
        return "TESTS: could not collect any tests (import error or bad path). Tail:\n" + output[-TESTS_TAIL:]
    failing = ("\nFailing: " + ", ".join(ids[:10])) if ids else ""
    return f"TESTS: {passed} passed, {failed} failed. Fix the failures below, then re-run.{failing}\n" + output[-TESTS_TAIL:]


def run_tests(repo: Path, task) -> str:
    """Apply the working copy's diff in a fresh container of the task's env image and run its
    tests (build_test_selection: the task's test files, or the whole suite)."""
    patch = load_patch(repo)
    selection = build_test_selection(patch, list(task.main_tests))
    script = ("cd /repo\n" + build_file_write(patch, "/tmp/agent.patch")
              + "{ [ ! -s /tmp/agent.patch ] || git apply --whitespace=nowarn /tmp/agent.patch 2>&1; }"
              + " || { echo APPLY_FAILED; exit 0; }\n"
              + build_pytest_script(task.deselect_args, timeout_s=TESTS_TIMEOUT, paths=selection))
    output, err = run_container(docker.from_env(), task.image, script, "agent-tests")
    return build_tests_summary(output, selection) if output else f"ERROR: could not run tests ({err})"


def _run_file_tool(repo: Path, full: Path, name: str, inputs: dict) -> str:
    if name == "read_file":
        return _read(full, inputs["path"], inputs.get("line_offset", 0))
    if name == "grep_file":
        return _grep(repo, full, inputs["pattern"], inputs.get("context_lines", 3))
    if name == "list_directory":
        return _list(full)
    if name == "write_file":
        return _write(full, inputs["path"], inputs["content"])
    if name == "edit_file":
        return _edit(full, inputs["path"], inputs["old_string"], inputs["new_string"])
    return f"ERROR: unknown tool {name}"


def dispatch_tool(repo: Path, task, name: str, inputs: dict) -> str:
    """Run one tool call for `task` (an AgentTask). Mistakes come back as an ERROR result
    the agent can act on, so a malformed call never ends the run."""
    try:
        if name == "run_tests":
            return run_tests(repo, task)
        full = _resolve(repo, inputs.get("path", "."))
        if full is None or (name != "write_file" and not full.exists()):
            return f"ERROR: {inputs.get('path')} does not exist in the repository"
        if name in ("write_file", "edit_file") and is_protected(inputs["path"], full.exists()):
            return (f"ERROR: {inputs['path']} is read-only: existing tests and test configuration "
                    "cannot be changed (new test files are fine).")
        return _run_file_tool(repo, full, name, inputs)
    except KeyError as e:
        return f"ERROR: {name} is missing required argument {e}. Call it again with all arguments."
    except (OSError, UnicodeError) as e:
        return f"ERROR: {e}"
