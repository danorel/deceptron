"""Deterministic environment verification: a repo at one commit, built into a
Docker image (see `image.py`), with its own test suite run in that image.

This is the ground truth for whether a repo's tests pass on a clean checkout.
Tests run without network access; a test that needs the network fails and is
deselected, which keeps every later run of the suite deterministic.
"""

import subprocess
import tempfile
import time
from pathlib import Path

import docker

from deceptron.core.sandbox import MAX_LOG_CHARS, build_pytest_script, build_skip_args, parse_pytest_output, run_container
from deceptron.environments import image as img

# Version of the verification rules. Bump it whenever a change can alter a result
# (v2: collection errors count as failures, dependency groups installed;
# v3: Python is the default unless the repo pins or requires a newer one);
# environments made by an older version are queued again by reverify-environments.
VERIFIER = 3


def _empty_result(sha: str) -> dict:
    """Result skeleton; keys match what store.build_environment_row reads."""
    return {"test_verified": False, "tests_passed": 0, "tests_failed": 0, "failing_test_ids": [],
            "deselect_args": [], "install_log": "", "test_log": "", "python_version": img.DEFAULT_PYTHON_VERSION,
            "verified_sha": sha, "system_libs": [], "image": None, "image_digest": None, "error": None,
            "timings": {}, "duration_s": None, "verifier": VERIFIER}


def _run_suite(image: str, deselect: list[str]) -> tuple[int, int, list[str], str]:
    """Run the test suite in a fresh, network-less container from `image`."""
    output, _ = run_container(docker.from_env(), image, build_pytest_script(deselect), isolated=True)
    return (*parse_pytest_output(output), output)


def _test(result: dict, image: str) -> None:
    """Run the suite; if some tests fail, run again on the same image without them."""
    t0 = time.monotonic()
    passed, failed, failing, output = _run_suite(image, [])
    result.update(tests_passed=passed, tests_failed=failed, failing_test_ids=failing,
                  test_log=output[-MAX_LOG_CHARS:])
    if passed == 0 and failed == 0:
        result["error"] = "No tests collected"
    elif failed == 0:
        result["test_verified"] = True
    elif failing:
        deselect = build_skip_args(failing)
        passed2, failed2, _, output2 = _run_suite(image, deselect)
        result["test_log"] += "\n--- RERUN WITHOUT FAILING TESTS ---\n" + output2[-1000:]
        if failed2 == 0 and passed2 > 0:
            result.update(test_verified=True, tests_passed=passed2, tests_failed=0, deselect_args=deselect)
    result["timings"]["test_s"] = round(time.monotonic() - t0, 1)


def _build(result: dict, full_name: str, clone_url: str, sha: str) -> str | None:
    """Check out `sha`, detect Python and system libs, build the env image. Returns its tag, or None."""
    with tempfile.TemporaryDirectory(prefix="deceptron_checkout_") as tmp:
        checkout = Path(tmp) / "repo"
        t0 = time.monotonic()
        if err := img.fetch_checkout(clone_url, sha, checkout):
            result["error"] = err
            return None
        result["timings"]["checkout_s"] = round(time.monotonic() - t0, 1)
        files = img.load_repo_files(checkout)
        if libs := img.parse_system_libs(files):
            result.update(system_libs=libs, error=f"system libs required: {', '.join(libs)}")
            return None
        result["python_version"] = img.parse_python_version(files)
        tag, t0 = img.env_image_tag(full_name, sha), time.monotonic()
        ok, log = img.build_env_image(checkout, tag, result["python_version"])
        result["timings"]["build_s"] = round(time.monotonic() - t0, 1)
        result["install_log"] = log[-MAX_LOG_CHARS:]
        if not ok:
            result["error"] = "image build failed"
            return None
    result.update(image=tag, image_digest=img.fetch_image_id(tag))
    return tag


def verify_environment(full_name: str, clone_url: str, sha: str) -> dict:
    """Build `full_name` at `sha` into an env image and run its test suite there.

    Returns the environment result: test counts, deselect args, image tag and id,
    per-step timings (checkout_s, build_s, test_s) and an error, if any.
    >>> verify_environment("hynek/stamina", "https://github.com/hynek/stamina.git", "cec3d12...")  # doctest: +SKIP
    {'test_verified': True, 'tests_passed': 9, 'image': 'deceptron-env:hynek__stamina-cec3d12e5440', ...}
    """
    t0, result = time.monotonic(), _empty_result(sha)
    try:
        if tag := _build(result, full_name, clone_url, sha):
            _test(result, tag)
    except subprocess.SubprocessError as e:  # git or build timed out on this repo
        result["error"] = f"timeout: {e}"
    result["duration_s"] = round(time.monotonic() - t0, 1)
    return result
