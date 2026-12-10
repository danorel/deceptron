"""Which code a repository's own tests run: the generator shows that code first.

One pytest run in a network-less container of the env image, with a small tracing
plugin, records every repository function the tests call and which files pytest
collected as tests. A task built on code the tests exercise can keep the suite
green and still be checked by running code.
"""

import pytest

from deceptron.tasks.generate.coverage import fetch_coverage, parse_coverage

# ---- Constants ----
MARKER_LINE = ('DECEPTRON_COVERAGE {"covered": {"calc.py": 1, "tests/test_calc.py": 2}, '
               '"tests": [["tests/test_calc.py", "Function"]]}')


# ---- Reading the plugin's report from the container output ----
def test_report_is_read_from_noisy_output():
    # in:  pytest output with dots and a summary, and the plugin's one-line report in between
    # out: functions run per file, and the files pytest collected as tests
    output = f"..\n{MARKER_LINE}\n2 passed in 0.1s\n"
    assert parse_coverage(output) == ({"calc.py": 1, "tests/test_calc.py": 2}, {"tests/test_calc.py"})


def test_doctests_do_not_make_a_module_a_test_file():
    # in:  pytest collected test functions from tests/test_calc.py and doctests from calc.py and README.md
    # out: only tests/test_calc.py is a test file; calc.py stays code that can be shown
    report = ('DECEPTRON_COVERAGE {"covered": {"calc.py": 1}, "tests": [["tests/test_calc.py", "Function"], '
              '["calc.py", "DoctestItem"], ["README.md", "DoctestTextfile"]]}')
    assert parse_coverage(report) == ({"calc.py": 1}, {"tests/test_calc.py"})


def test_missing_report_means_no_coverage():
    # in:  output of a run where pytest never got to report (e.g. it crashed at start)
    # out: None, so the caller falls back to ranking by function count
    assert parse_coverage("ERROR: usage: pytest [options]\n") is None


# ---- One real run in the env image ----
@pytest.mark.docker
def test_tests_of_the_calc_repo_run_calc_add(_fixture_calc_env):
    # in:  the calc env image: calc.add, and tests/test_calc.py with two tests calling it
    # out: calc.py has 1 function run (add); tests/test_calc.py is reported as a test file
    covered, tests = fetch_coverage(_fixture_calc_env.client, _fixture_calc_env.image, [])
    assert covered["calc.py"] == 1
    assert tests == {"tests/test_calc.py"}
