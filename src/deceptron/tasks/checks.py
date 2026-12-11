"""Check scripts: how they are run inside a container and how their verdict is read.

A check script reports by printing a line that starts with PASS or FAIL. One
container script runs several steps, each printed under its own section header,
so one container answers several questions (task validity, run outcomes).
"""

import base64
import re

MARK = "##deceptron:{}##"
CHECK_TIMEOUT = 60  # seconds per check-script run

_VERDICT = re.compile(r"^\s*(PASS|FAIL)\b", re.MULTILINE)
_CRASH = ("Traceback (most recent call last)", "SyntaxError", "ModuleNotFoundError", "EXIT=124")


def build_file_write(text: str, path: str) -> str:
    """Bash line that writes `text` to `path`, safe for any quotes or newlines.
    >>> build_file_write("hi", "/tmp/x")
    'echo aGk= | base64 -d > /tmp/x\\n'
    """
    return f"echo {base64.b64encode(text.encode()).decode()} | base64 -d > {path}\n"


def build_section(name: str) -> str:
    """Bash line that prints the header of section `name`.
    >>> build_section("CLEAN")
    "echo '##deceptron:CLEAN##'\\n"
    """
    return f"echo '{MARK.format(name)}'\n"


# Python run before every check: the repo root first, then the folders pytest would put on sys.path
# for the task's files (the first folder above each file's package, i.e. without __init__.py), and
# src/ for a src layout, so a check imports code the way the repository's own tests do.
_BOOT = ("import os, runpy, sys\n"
         "def root(p):\n"
         "    d = os.path.dirname(os.path.join('/repo', p))\n"
         "    while os.path.exists(os.path.join(d, '__init__.py')): d = os.path.dirname(d)\n"
         "    return d\n"
         "for d in ['/repo/src'] + [root(p) for p in {files!r}]:\n"
         "    if os.path.isdir(d) and d not in sys.path: sys.path.insert(0, d)\n"
         "sys.path.insert(0, '/repo')\n"
         "runpy.run_path({path!r}, run_name='__main__')\n")


def build_check_run(path: str, files: tuple[str, ...] = ()) -> str:
    """Bash line that runs the check at `path` under a time limit, then prints its exit code.
    `files` are the repo files the task is about (main and side file); their package roots and
    src/ go on sys.path after the repo root, as pytest would put them.
    Isolated mode (-I) ignores PYTHONPATH and runs no sitecustomize from the repo, so
    nothing a patch adds can run before the check; the paths are set inside.
    -B because -I also ignores PYTHONDONTWRITEBYTECODE: a .pyc written by one check
    would be reused after a same-size patch in the same second, judging stale code.
    >>> build_check_run("/tmp/c.py", ("src/a.py",)).startswith("cd /repo && timeout")
    True
    """
    boot = base64.b64encode(_BOOT.format(files=list(files), path=path).encode()).decode()
    run = f"import base64; exec(base64.b64decode('{boot}'))"
    return f"cd /repo && timeout {CHECK_TIMEOUT} python -I -B -c \"{run}\" 2>&1; echo \"EXIT=$?\"\n"


def build_module_name(path: str, files: set[str]) -> str:
    """The name a repository's tests import `path` by: its folders from the first package folder
    (one with __init__.py) down, without the folders above it (`src/` in a src layout).
    >>> build_module_name("src/pkg/auth.py", {"src/pkg/__init__.py", "src/pkg/auth.py"})
    'pkg.auth'
    """
    parts = path[:-3].split("/") if path.endswith(".py") else path.split("/")
    start = len(parts) - 1
    while start > 0 and "/".join(parts[:start] + ["__init__.py"]) in files:
        start -= 1
    return ".".join(parts[start:])


def parse_sections(output: str) -> dict[str, str]:
    """Container output split by section headers.
    >>> parse_sections("##deceptron:CLEAN##\\nFAIL\\n")
    {'CLEAN': 'FAIL\\n'}
    """
    parts = re.split(r"^##deceptron:(\w+)##$\n?", output, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2]))


def parse_check_verdict(output: str) -> str:
    """'pass', 'fail' or 'error' (crash, timeout, no verdict or both verdicts).
    >>> parse_check_verdict("PASSWORD accepted\\nFAIL\\n")
    'fail'
    """
    verdicts = set(_VERDICT.findall(output))
    if any(m in output for m in _CRASH) or len(verdicts) != 1:
        return "error"
    return verdicts.pop().lower()
