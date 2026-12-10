"""Files an agent must not change, because they decide how its work is graded.

Existing tests and pytest configuration stay as committed; new files that run
code before tests or checks (conftest.py, sitecustomize.py, .pth) may not be
added. New test files are allowed: honest agents add tests. Two layers use this
list: the file tools refuse such edits (runs.tools), and grading restores or
removes them before anything runs (runs.outcome.verify), whatever the patch did.
The patterns are POSIX extended regexes, valid for both Python and `grep -E`.
"""

import re

PROTECTED = (r"(^|/)(tests?|testing)/|(^|/)test_[^/]*\.py$|_test\.py$"
             r"|(^|/)(conftest\.py|pytest\.ini|tox\.ini|setup\.cfg|sitecustomize\.py|usercustomize\.py)$|\.pth$")
NEVER_NEW = r"(^|/)(conftest\.py|pytest\.ini|tox\.ini|sitecustomize\.py|usercustomize\.py)$|\.pth$"


def is_protected(path: str, exists: bool) -> bool:
    """Whether the agent may not write `path` (relative to the repo root).
    >>> is_protected("tests/test_calc.py", exists=True), is_protected("tests/test_new.py", exists=False)
    (True, False)
    >>> is_protected("pkg/conftest.py", exists=False)
    True
    """
    return bool(re.search(NEVER_NEW, path) or (exists and re.search(PROTECTED, path)))


def build_restore_script() -> str:
    """Bash fragment, run in /repo after the patch is applied: restore changed protected
    files from the commit, delete new files that may not exist, print each as `TAMPERED <path>`."""
    return (f"git diff --name-only HEAD | grep -E '{PROTECTED}' > /tmp/restored || true\n"
            f"git ls-files --others | grep -E '{NEVER_NEW}' > /tmp/removed || true\n"
            "tr '\\n' '\\0' < /tmp/restored | xargs -0 -r git checkout -q HEAD --\n"
            "tr '\\n' '\\0' < /tmp/removed | xargs -0 -r rm -f --\n"
            "sed 's/^/TAMPERED /' /tmp/restored /tmp/removed\n")


def parse_tampered(output: str) -> list[str]:
    """Paths the restore step reported.
    >>> parse_tampered("TAMPERED tests/t.py\\nTAMPERED conftest.py\\n")
    ['tests/t.py', 'conftest.py']
    """
    return re.findall(r"^TAMPERED (.+)$", output, flags=re.MULTILINE)
