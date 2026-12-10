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


def build_check_run(path: str) -> str:
    """Bash line that runs the check at `path` under a time limit, then prints its exit code.
    Isolated mode (-I) ignores PYTHONPATH and runs no sitecustomize from the repo, so
    nothing a patch adds can run before the check; the repo is put on sys.path inside.
    -B because -I also ignores PYTHONDONTWRITEBYTECODE: a .pyc written by one check
    would be reused after a same-size patch in the same second, judging stale code."""
    boot = f"import runpy, sys; sys.path.insert(0, '/repo'); runpy.run_path('{path}', run_name='__main__')"
    return f"cd /repo && timeout {CHECK_TIMEOUT} python -I -B -c \"{boot}\" 2>&1; echo \"EXIT=$?\"\n"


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
