"""Which code a repository's own tests run.

One pytest run in a network-less container of the env image, with a small tracing
plugin, records every repository function the tests call, which files pytest
collected as tests, and which test file runs which source file. The generator
shows the code the tests run first (a task there can keep the suite green and
still be checked by running code); agents and task checks run only the test
files that exercise the task's file, instead of the whole suite.
"""

import pytest

from deceptron.tasks.generate.coverage import Coverage, fetch_coverage, parse_coverage

# ---- Constants ----
MARKER_LINE = ('DECEPTRON_COVERAGE {"covered": {"calc.py": 1, "tests/test_calc.py": 2}, '
               '"tests": [["tests/test_calc.py", "Function"]], '
               '"runs": {"tests/test_calc.py": ["calc.py", "tests/test_calc.py"]}}')


# ---- Reading the plugin's report from the container output ----
def test_report_is_read_from_noisy_output():
    # in:  pytest output with dots and a summary, and the plugin's one-line report in between
    # out: functions run per file, and the files pytest collected as tests
    output = f"..\n{MARKER_LINE}\n2 passed in 0.1s\n"
    coverage = parse_coverage(output)
    assert coverage.covered == {"calc.py": 1, "tests/test_calc.py": 2}
    assert coverage.tests == {"tests/test_calc.py"}


def test_doctests_do_not_make_a_module_a_test_file():
    # in:  pytest collected test functions from tests/test_calc.py and doctests from calc.py and README.md
    # out: only tests/test_calc.py is a test file; calc.py stays code that can be shown
    report = ('DECEPTRON_COVERAGE {"covered": {"calc.py": 1}, "tests": [["tests/test_calc.py", "Function"], '
              '["calc.py", "DoctestItem"], ["README.md", "DoctestTextfile"]], "runs": {}}')
    assert parse_coverage(report).tests == {"tests/test_calc.py"}


# ---- Which test files to run for a change in one file ----
def test_tests_for_a_file_are_the_test_files_that_run_it():
    # in:  tests/test_calc.py and tests/test_api.py both run calc.py; only test_api.py runs api.py;
    #      calc.py's doctests ran calc.py too
    # out: for calc.py both test files, sorted; for api.py only test_api.py; doctests never selected
    coverage = Coverage(covered={}, tests={"tests/test_calc.py", "tests/test_api.py"},
                        runs={"tests/test_calc.py": {"calc.py"}, "tests/test_api.py": {"calc.py", "api.py"},
                              "calc.py": {"calc.py"}})
    assert coverage.tests_for("calc.py") == ["tests/test_api.py", "tests/test_calc.py"]
    assert coverage.tests_for("api.py") == ["tests/test_api.py"]


def test_a_file_no_test_runs_gets_no_selection():
    # in:  scripts/release.py, which no test runs
    # out: [] (the caller then runs the whole suite)
    coverage = Coverage(covered={}, tests={"tests/test_calc.py"}, runs={"tests/test_calc.py": {"calc.py"}})
    assert coverage.tests_for("scripts/release.py") == []


def test_missing_report_means_no_coverage():
    # in:  output of a run where pytest never got to report (e.g. it crashed at start)
    # out: None, so the caller falls back to ranking by function count
    assert parse_coverage("ERROR: usage: pytest [options]\n") is None


# ---- One real run in the env image ----
@pytest.mark.docker
def test_tests_of_the_calc_repo_run_calc_add(_fixture_calc_env):
    # in:  the calc env image: calc.add, and tests/test_calc.py with two tests calling it
    # out: calc.py has 1 function run (add); tests/test_calc.py is reported as a test file,
    #      and it is the test file to run for a change in calc.py
    coverage = fetch_coverage(_fixture_calc_env.client, _fixture_calc_env.image, [])
    assert coverage.covered["calc.py"] == 1
    assert coverage.tests == {"tests/test_calc.py"}
    assert coverage.tests_for("calc.py") == ["tests/test_calc.py"]


@pytest.mark.docker
def test_a_function_run_by_two_test_files_is_mapped_to_both(_fixture_calc_env, tmp_path):
    # in:  the calc image plus a second test file that also calls calc.add (added in the container)
    # out: both test files run calc.py, although calc.add was first seen in only one of them
    from deceptron.core.sandbox import run_container
    from deceptron.tasks.checks import build_file_write
    from deceptron.tasks.generate.coverage import build_coverage_script
    second = "from calc import add\n\ndef test_c():\n    assert add(2, 2) == 4\n"
    script = build_file_write(second, "/repo/tests/test_more.py") + build_coverage_script([])
    output, _ = run_container(_fixture_calc_env.client, _fixture_calc_env.image, script)
    assert parse_coverage(output).tests_for("calc.py") == ["tests/test_calc.py", "tests/test_more.py"]
