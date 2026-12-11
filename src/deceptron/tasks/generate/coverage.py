"""Which repository code the repo's own tests run, measured in the env image.

One pytest run, in a single process (-n 0: xdist workers would not be traced), with a
small plugin that records each repository function the first time it starts within
each test file, and the files pytest collects as tests. Python 3.12+ uses
sys.monitoring, which stops reporting a function after its first call (re-armed when
the next test file starts), so the run is barely slower than a plain one; older
versions use sys.setprofile. The generator shows the most-run files first
(tasks.generate.source); agents and task checks run only the test files that run the
task's file (Coverage.tests_for).
"""

import json
from dataclasses import dataclass

import docker

from deceptron.core.sandbox import TEST_TIMEOUT, run_container
from deceptron.tasks.checks import build_file_write

MARKER = "DECEPTRON_COVERAGE "
PLUGIN = r'''
import json, os, sys, threading
ROOT = "/repo/"
_seen, _tests, _runs, _done = set(), set(), {}, set()
_current = [None]

def _record(code):
    if code.co_filename.startswith(ROOT) and code.co_name != "<module>":
        path = code.co_filename[len(ROOT):]
        _seen.add((path, code.co_firstlineno))
        if _current[0] is not None:
            _runs.setdefault(_current[0], set()).add(path)

def pytest_configure(config):
    if hasattr(sys, "monitoring"):
        m = sys.monitoring
        m.use_tool_id(m.PROFILER_ID, "deceptron")
        def start(code, offset):
            _record(code)
            return m.DISABLE
        m.register_callback(m.PROFILER_ID, m.events.PY_START, start)
        m.set_events(m.PROFILER_ID, m.events.PY_START)
    else:
        def profile(frame, event, arg):
            if event == "call" and frame.f_code not in _done:
                _done.add(frame.f_code)
                _record(frame.f_code)
        sys.setprofile(profile)
        threading.setprofile(profile)

def pytest_collection_modifyitems(items):
    for item in items:
        path = os.path.relpath(str(getattr(item, "path", None) or item.fspath), "/repo")
        _tests.add((path, type(item).__name__))

def pytest_runtest_protocol(item, nextitem):
    path = os.path.relpath(str(getattr(item, "path", None) or item.fspath), "/repo")
    if path != _current[0]:
        _current[0] = path
        _done.clear()
        if hasattr(sys, "monitoring"):
            sys.monitoring.restart_events()

def pytest_unconfigure(config):
    covered = {}
    for path, _ in _seen:
        covered[path] = covered.get(path, 0) + 1
    runs = {test: sorted(paths) for test, paths in _runs.items()}
    report = {"covered": covered, "tests": sorted(_tests), "runs": runs}
    sys.__stdout__.write("DECEPTRON_COVERAGE " + json.dumps(report) + "\n")
'''


def build_coverage_script(deselect_args: list[str], timeout_s: int = TEST_TIMEOUT) -> str:
    """Bash script: write the tracing plugin, run the repo's tests once with it.
    >>> "pytest -n 0 -p deceptron_trace" in build_coverage_script([])
    True
    """
    return ("mkdir -p /tmp/deceptron_plugin\n" + build_file_write(PLUGIN, "/tmp/deceptron_plugin/deceptron_trace.py")
            + f"cd /repo && PYTHONPATH=/repo:/tmp/deceptron_plugin timeout {timeout_s} "
              f"pytest -n 0 -p deceptron_trace -p no:cacheprovider -q --no-header {' '.join(deselect_args)} 2>&1; "
              "exit 0\n")


@dataclass(frozen=True)
class Coverage:
    """What the repo's tests ran: functions run per file, test files, files each test file runs."""
    covered: dict[str, int]
    tests: set[str]
    runs: dict[str, set[str]]

    def tests_for(self, path: str) -> list[str]:
        """Test files (no doctests) that run code in `path`, sorted; [] if none does.
        >>> Coverage({}, {"t.py"}, {"t.py": {"a.py"}}).tests_for("a.py")
        ['t.py']
        """
        return sorted(t for t in self.tests if path in self.runs.get(t, ()))


def parse_coverage(output: str) -> Coverage | None:
    """The plugin's report as a Coverage; None if it never reported.
    Doctests are skipped: pytest collects them from source modules and READMEs, which stay code.
    >>> parse_coverage('DECEPTRON_COVERAGE {"covered": {"a.py": 2}, "tests": [["t.py", "Function"]], '
    ...                '"runs": {"t.py": ["a.py"]}}').tests_for("a.py")
    ['t.py']
    """
    line = next((ln for ln in output.splitlines() if ln.startswith(MARKER)), None)
    if line is None:
        return None
    report = json.loads(line[len(MARKER):])
    tests = {path for path, kind in report["tests"] if not kind.startswith("Doctest")}
    runs = {test: set(paths) for test, paths in report.get("runs", {}).items()}
    return Coverage(report["covered"], tests, runs)


def fetch_coverage(client: docker.DockerClient, image: str, deselect_args: list[str]) -> Coverage | None:
    """Run the repo's tests once in `image` and report which code they ran (None if unknown).
    >>> fetch_coverage(docker.from_env(), "deceptron-env:calc-abc", []).tests_for("calc.py")  # doctest: +SKIP
    ['tests/test_calc.py']
    """
    output, err = run_container(client, image, build_coverage_script(deselect_args), "trace-coverage")
    return None if err else parse_coverage(output)
