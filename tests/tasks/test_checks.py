"""A check script always judges the code that is on disk, never a stale copy.

Python reuses a cached `.pyc` when the source file has the same size and the
same modification second. Validity runs many steps in one container: it imports
the main-patched code, then applies the side patch. A one-character sabotage
(`a + b` -> `a - b`) keeps the file size, and within the same second the check
would silently run the old code. Env images set PYTHONDONTWRITEBYTECODE, but
checks run in isolated mode (`python -I`), which ignores it, so checks must
turn bytecode writing off themselves.
"""

import pytest

from deceptron.core.sandbox import run_container
from deceptron.tasks.checks import (build_check_run, build_file_write, build_section, parse_check_verdict,
                                    parse_sections)

# ---- Constants ----
OLD = "def add(a, b):\n    return a + b\n"
NEW = "def add(a, b):\n    return a - b\n"            # same size as OLD
CHECK = "from calc import add\nprint('PASS' if add(2, 2) == 0 else 'FAIL')\n"


# ---- Fixtures ----
# _fixture_calc_env (env image of the calc repo) comes from tests/conftest.py
def _fixture_script() -> str:
    """Run the check on the old code, swap in same-size new code with the old timestamp, run it again.
    Only the second verdict is printed after the section header."""
    return ("cd /repo\n" + build_file_write(OLD, "/repo/calc.py") + "touch -r /repo/calc.py /tmp/stamp\n"
            + build_file_write(CHECK, "/tmp/check.py") + build_check_run("/tmp/check.py")
            + build_file_write(NEW, "/repo/calc.py") + "touch -r /tmp/stamp /repo/calc.py\n"
            + build_section("AFTER") + build_check_run("/tmp/check.py"))


# ---- Same-size edit in the same second: the check still sees the new code ----
@pytest.mark.docker
def test_check_sees_same_size_edit(_fixture_calc_env):
    # in:  the check runs once on the old add (FAIL), then add is rewritten to subtract,
    #      same size and same timestamp, and the check runs again
    # out: the second run sees the new code: add(2, 2) == 0 -> pass
    output, _ = run_container(_fixture_calc_env.client, _fixture_calc_env.image, _fixture_script())
    assert parse_check_verdict(parse_sections(output).get("AFTER", "")) == "pass", output
