"""Docker work on one machine shares its CPUs fairly.

Every container (task checks, agent test runs, outcome checks) takes one of a
fixed number of slots before it starts, and its pytest uses only the cores of
its slot. Without that, 30 jobs each starting pytest on every core slowed every
test suite to a crawl and agents' test runs timed out.
"""

import threading
import time

from deceptron.core.sandbox import CPUS, build_pytest_script, docker_slot

# ---- Constants ----
SLOTS = 2


# ---- Fixtures ----
def _fixture_hold(slot_dir, seconds: float, started: list) -> threading.Thread:
    """A thread that takes a slot, records when, and keeps it for `seconds`."""
    def hold():
        with docker_slot(slots=SLOTS, folder=slot_dir):
            started.append(time.monotonic())
            time.sleep(seconds)
    return threading.Thread(target=hold)


# ---- Slots: at most SLOTS containers at once, the rest wait ----
def test_a_third_job_waits_for_a_free_slot(tmp_path):
    # in:  3 jobs at once, 2 slots, each job holds its slot for 0.5 s
    # out: 2 start at once; the 3rd starts only after one of them is done (>= 0.4 s later)
    started: list[float] = []
    threads = [_fixture_hold(tmp_path, 0.5, started) for _ in range(3)]
    t0 = time.monotonic()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    waits = sorted(s - t0 for s in started)
    assert waits[1] < 0.3 and waits[2] >= 0.4


def test_a_slot_is_given_back_after_an_error(tmp_path):
    # in:  a job that fails inside its slot, with 1 slot in all
    # out: the next job still gets the slot right away
    try:
        with docker_slot(slots=1, folder=tmp_path):
            raise RuntimeError("container failed")
    except RuntimeError:
        pass
    t0 = time.monotonic()
    with docker_slot(slots=1, folder=tmp_path):
        assert time.monotonic() - t0 < 0.5


# ---- pytest uses the cores of its slot, not every core of the machine ----
def test_pytest_workers_match_the_slot():
    # in:  the test-suite script
    # out: pytest -n CPUS (2), never -n auto
    script = build_pytest_script([])
    assert f"pytest -n {CPUS} " in script and "-n auto" not in script


# ---- Selected test files: only those run; none given means the whole suite ----
def test_selected_test_files_are_passed_to_pytest():
    # in:  two selected test files, one deselected test
    # out: both files on the pytest command line, after the deselect argument
    script = build_pytest_script(["--deselect tests/test_a.py::t"], paths=["tests/test_a.py", "tests/test_b.py"])
    assert "--deselect tests/test_a.py::t tests/test_a.py tests/test_b.py 2>&1" in script


def test_no_selection_runs_the_whole_suite():
    # in:  no selected files
    # out: pytest gets no file argument, so it collects the whole suite
    assert "--no-header  2>&1" in build_pytest_script([])
