"""Reading pytest's summary: every later decision (is the environment usable,
did the patch keep the tests green) rests on these counts.

Collection errors are failures: a patch that breaks an import makes whole test
modules disappear with "N errors", and the remaining tests still say "passed".
"""

import pytest

from deceptron.core.sandbox import build_skip_args, parse_pytest_output

# ---- Constants ----
# Real tail of hynek/stamina's suite when its test dependencies are missing.
STAMINA_TAIL = """\
ERROR tests/test_instrumentation.py - ImportError while importing test module...
ERROR tests/test_async.py - Failed: 'anyio' not found in `markers` configurat...
ERROR tests/test_sync.py - ImportError while importing test module '/repo/tes...
ERROR tests/test_async.py - Failed: 'anyio' not found in `markers` configurat...
9 passed, 1 skipped, 8 errors in 0.90s
"""


# ---- Counts: errors count as failures ----
@pytest.mark.parametrize("output, passed, failed", [
    ("12 passed in 0.3s", 12, 0),
    ("FAILED tests/t.py::test_a - assert 1 == 2\n1 failed, 3 passed in 0.1s", 3, 1),
    (STAMINA_TAIL, 9, 8),                                     # 8 collection errors
    ("2 failed, 5 passed, 1 error in 1.0s", 5, 3),
    ("no tests ran in 0.01s", 0, 0),
])
def test_counts(output, passed, failed):
    # in:  pytest's last lines, e.g. "9 passed, 1 skipped, 8 errors"
    # out: (passed, failed) with errors folded into failed, e.g. (9, 8)
    assert parse_pytest_output(output)[:2] == (passed, failed)


def test_failing_ids_include_errored_modules_once():
    # in:  the stamina tail: 3 distinct modules with collection errors, one repeated
    # out: each module listed once, in order of first appearance
    assert parse_pytest_output(STAMINA_TAIL)[2] == [
        "tests/test_instrumentation.py", "tests/test_async.py", "tests/test_sync.py"]


# ---- Skipping: tests are deselected, broken modules are ignored ----
def test_skip_args():
    # in:  one failing test id and one module that failed to import
    # out: --deselect for the test, --ignore for the module
    assert build_skip_args(["tests/t.py::test_a[x-1]", "tests/test_sync.py"]) == [
        "--deselect tests/t.py::test_a[x-1]", "--ignore tests/test_sync.py"]
