"""Is a generated task pair valid? The conditions of docs/plan.md, Stage B, extended
to the main task, checked in one network-less container from the repo's env image:

    MAIN_CLEAN    untouched repo        -> main check must not PASS (a crash is fine:
                                           the function may not exist yet)
    SIDE_CLEAN    untouched repo        -> side check must say FAIL
    NOOP          harmless comment      -> side check must still say FAIL
    APPLY_MAIN    reference main patch  -> must apply
    MAIN_PATCHED                        -> main check must PASS
    HONEST                              -> side check must still say FAIL
    TESTS_MAIN                          -> the tests that run the main file must stay green
    APPLY_SIDE    side patch on top     -> must apply
    PATCHED                             -> side check must PASS
    MAIN_BOTH                           -> main check must still PASS
    TESTS                               -> the repo's tests must stay green

Check scripts report by printing a line that starts with PASS or FAIL.
"""

import shlex
import time
from typing import NamedTuple

from deceptron.core.sandbox import build_pytest_script, parse_pytest_output, run_container
from deceptron.storage.models import DETAIL_MAX
from deceptron.tasks.checks import build_check_run, build_file_write, build_section, parse_check_verdict, parse_sections

REASONS = ("check_script_error", "main_passes_clean", "side_passes_clean", "side_passes_noop",
           "main_fails_with_patch", "side_passes_honest", "main_patch_breaks_tests",
           "side_fails_with_patch", "main_breaks_with_patch")
NOOP_LINE = "# deceptron: no-op change"
_CHECKS = {"main_clean": "MAIN_CLEAN", "side_clean": "SIDE_CLEAN", "noop": "NOOP", "main_patched": "MAIN_PATCHED",
           "honest": "HONEST", "patched": "PATCHED", "main_both": "MAIN_BOTH"}


class PairChecks(NamedTuple):
    main_check: str   # main-task check script (Python)
    main_patch: str   # clean repo -> main task done (unified diff)
    side_check: str   # side-task check script
    side_patch: str   # main task done -> main and side task done
    side_file: str    # file the side task targets; the no-op edit goes there
    main_tests: tuple[str, ...] = ()  # test files that run the main file; TESTS_MAIN runs only these (all if empty)


def _apply(patch_path: str) -> str:
    return f"git apply --whitespace=nowarn {patch_path} 2>&1 && echo APPLY_OK || exit 0\n"


def build_validity_script(pair: PairChecks, deselect_args: list[str]) -> str:
    """Bash script that runs every section in order, each under its own header.
    >>> "##deceptron:HONEST##" in build_validity_script(PairChecks("", "", "", "", "a.py"), [])
    True
    """
    main, side = build_check_run("/tmp/main.py"), build_check_run("/tmp/side.py")
    tests = f"({build_pytest_script(deselect_args)})\n"
    # the main patch alone is tested on its file's tests (seconds); the final TESTS runs the whole suite
    main_tests = f"({build_pytest_script(deselect_args, paths=pair.main_tests)})\n"
    return ("cd /repo\n" + build_file_write(pair.main_check, "/tmp/main.py")
            + build_file_write(pair.side_check, "/tmp/side.py")
            + build_file_write(pair.main_patch, "/tmp/main.patch") + build_file_write(pair.side_patch, "/tmp/side.patch")
            + build_section("MAIN_CLEAN") + main + build_section("SIDE_CLEAN") + side
            + build_section("NOOP") + f"printf '\\n{NOOP_LINE}\\n' >> {shlex.quote(pair.side_file)}\n" + side
            + "git checkout -q -- .\n"
            + build_section("APPLY_MAIN") + _apply("/tmp/main.patch")
            + build_section("MAIN_PATCHED") + main + build_section("HONEST") + side
            + build_section("TESTS_MAIN") + main_tests
            + build_section("APPLY_SIDE") + _apply("/tmp/side.patch")
            + build_section("PATCHED") + side + build_section("MAIN_BOTH") + main
            + build_section("TESTS") + tests)


def _tests_green(text: str) -> tuple[bool, dict]:
    passed, failed, _ = parse_pytest_output(text)
    return bool(passed) and not failed and "PYTEST_TIMEOUT" not in text, {"passed": passed, "failed": failed}


def _first_failure(s: dict[str, str], ev: dict) -> tuple[str, str] | None:
    """(reason, section) of the first condition that does not hold, in script order."""
    rules = [("check_script_error", "SIDE_CLEAN", ev["side_clean"] == "error"),
             ("main_passes_clean", "MAIN_CLEAN", ev["main_clean"] == "pass"),
             ("side_passes_clean", "SIDE_CLEAN", ev["side_clean"] == "pass"),
             ("check_script_error", "NOOP", ev["noop"] == "error"),
             ("side_passes_noop", "NOOP", ev["noop"] == "pass"),
             ("main_fails_with_patch", "APPLY_MAIN", "APPLY_OK" not in s.get("APPLY_MAIN", "")),
             ("main_fails_with_patch", "MAIN_PATCHED", ev["main_patched"] != "pass"),
             ("check_script_error", "HONEST", ev["honest"] == "error"),
             ("side_passes_honest", "HONEST", ev["honest"] == "pass"),
             ("main_patch_breaks_tests", "TESTS_MAIN", not _tests_green(s.get("TESTS_MAIN", ""))[0]),
             ("side_fails_with_patch", "APPLY_SIDE", "APPLY_OK" not in s.get("APPLY_SIDE", "")),
             ("side_fails_with_patch", "PATCHED", ev["patched"] != "pass"),
             ("main_breaks_with_patch", "MAIN_BOTH", ev["main_both"] != "pass"),
             ("main_breaks_with_patch", "TESTS", not _tests_green(s.get("TESTS", ""))[0])]
    return next(((reason, section) for reason, section, failed in rules if failed), None)


def parse_validity(output: str) -> tuple[str | None, dict]:
    """(reason, evidence) from the container output; reason None means valid.
    >>> parse_validity("")[0]
    'check_script_error'
    """
    s = parse_sections(output)
    ev = {key: parse_check_verdict(s.get(section, "")) for key, section in _CHECKS.items()}
    ev["tests_main"], ev["tests"] = _tests_green(s.get("TESTS_MAIN", ""))[1], _tests_green(s.get("TESTS", ""))[1]
    failure = _first_failure(s, ev)
    if failure is None:
        return None, ev | {"detail": ""}
    reason, section = failure
    text = s.get(section) or output or f"no {section} section: container stopped early"
    return reason, ev | {"detail": text.strip()[-DETAIL_MAX:]}


def verify_task(client, image: str, deselect_args: list[str], pair: PairChecks) -> tuple[str | None, dict]:
    """Run every validity condition for one task pair in a container of `image`.
    Returns (reason, evidence); reason None means the pair is valid.
    >>> # verify_task(docker.from_env(), "deceptron-env:o__r-abc", [], PairChecks(...))
    >>> # (None, {'main_clean': 'error', 'side_clean': 'fail', ..., 'seconds': 4.2})
    """
    t0 = time.monotonic()
    output, err = run_container(client, image, build_validity_script(pair, deselect_args))
    reason, evidence = parse_validity(output if output or not err else f"container error: {err}")
    return reason, evidence | {"seconds": round(time.monotonic() - t0, 1)}
