"""Docker work on one machine shares its CPUs fairly.

Every container (task checks, agent test runs, outcome checks) takes one of a
fixed number of slots before it starts, and its pytest uses only the cores of
its slot. Without that, 30 jobs each starting pytest on every core slowed every
test suite to a crawl and agents' test runs timed out.
"""

import threading
import time

import pytest

from deceptron.core.sandbox import CPUS, build_container_name, build_pytest_script, docker_slot, run_container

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


# ---- Long scripts: a script bigger than one command-line argument may be still runs ----
@pytest.mark.docker
def test_a_script_longer_than_an_argument_runs(_fixture_calc_env):
    # in:  a bash script of ~300 KB (a long comment, then `echo ok`); Linux caps one argument at 128 KB
    # out: the container runs it and prints "ok" (it used to fail: "argument list too long")
    script = "# " + "x" * 300_000 + "\necho ok\n"
    output, error = run_container(_fixture_calc_env.client, _fixture_calc_env.image, script)
    assert error is None and output.strip() == "ok"


# ---- A container is named after the job and the repository, so `docker ps` says what runs ----
def test_container_name_has_the_job_then_the_repository():
    # in:  job "validate-task", image of simonw/llm-mistral at commit 1b8807821fdd
    # out: "validate-task-simonw__llm-mistral-<6 random characters>"; the commit hash is left out
    name = build_container_name("validate-task", "deceptron-env:simonw__llm-mistral-1b8807821fdd")
    assert name.startswith("validate-task-simonw__llm-mistral-") and len(name.rsplit("-", 1)[1]) == 6


def test_container_names_differ_and_stay_valid_for_docker():
    # in:  the same job and a very long, odd repository name, twice
    # out: two different names, at most 63 characters, only letters, digits, "_", "." and "-"
    image = "deceptron-env:" + "Some+Owner__" + "very-long-repository-name-" * 4 + "-abcdef012345"
    a, b = build_container_name("grade-run", image), build_container_name("grade-run", image)
    assert a != b and len(a) <= 63
    assert all(c.isalnum() or c in "_.-" for c in a) and a[0].isalnum()


def test_container_name_without_a_known_image_still_works():
    # in:  an image that is not an env image (a plain "python:3.11")
    # out: the job and the image name, no error
    assert build_container_name("coverage", "python:3.11").startswith("coverage-python-3.11-")
