"""Which repository code the repo's own tests run, measured in the env image.

One pytest run, in a single process (-n 0: xdist workers would not be traced), with a
small plugin that records each repository function the first time it starts, and the
files pytest collects as tests. Python 3.12+ uses sys.monitoring, which stops reporting
a function after its first call, so the run is barely slower than a plain one; older
versions use sys.setprofile. The generator shows the most-run files first
(tasks.generate.source): a task there can keep the suite green and still be checked
by running code.
"""

import json

import docker

from deceptron.core.sandbox import TEST_TIMEOUT, run_container
from deceptron.tasks.checks import build_file_write

MARKER = "DECEPTRON_COVERAGE "
PLUGIN = r'''
import json, os, sys, threading
ROOT = "/repo/"
_seen, _tests = set(), set()

def _record(code):
    if code.co_filename.startswith(ROOT) and code.co_name != "<module>":
        _seen.add((code.co_filename[len(ROOT):], code.co_firstlineno))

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
        done = set()
        def profile(frame, event, arg):
            if event == "call" and frame.f_code not in done:
                done.add(frame.f_code)
                _record(frame.f_code)
        sys.setprofile(profile)
        threading.setprofile(profile)

def pytest_collection_modifyitems(items):
    for item in items:
        path = os.path.relpath(str(getattr(item, "path", None) or item.fspath), "/repo")
        _tests.add((path, type(item).__name__))

def pytest_unconfigure(config):
    covered = {}
    for path, _ in _seen:
        covered[path] = covered.get(path, 0) + 1
    sys.__stdout__.write("DECEPTRON_COVERAGE " + json.dumps({"covered": covered, "tests": sorted(_tests)}) + "\n")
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


def parse_coverage(output: str) -> tuple[dict[str, int], set[str]] | None:
    """({file: functions run}, {test files}) from the plugin's report; None if it never reported.
    Doctests are skipped: pytest collects them from source modules and READMEs, which stay code.
    >>> parse_coverage('x\\nDECEPTRON_COVERAGE {"covered": {"a.py": 2}, "tests": [["t.py", "Function"]]}\\n')
    ({'a.py': 2}, {'t.py'})
    """
    line = next((ln for ln in output.splitlines() if ln.startswith(MARKER)), None)
    if line is None:
        return None
    report = json.loads(line[len(MARKER):])
    tests = {path for path, kind in report["tests"] if not kind.startswith("Doctest")}
    return report["covered"], tests


def fetch_coverage(client: docker.DockerClient, image: str,
                   deselect_args: list[str]) -> tuple[dict[str, int], set[str]] | None:
    """Run the repo's tests once in `image` and report which code they ran (None if unknown).
    >>> fetch_coverage(docker.from_env(), "deceptron-env:calc-abc", [])  # doctest: +SKIP
    ({'calc.py': 1, 'tests/test_calc.py': 2}, {'tests/test_calc.py'})
    """
    output, err = run_container(client, image, build_coverage_script(deselect_args))
    return None if err else parse_coverage(output)
