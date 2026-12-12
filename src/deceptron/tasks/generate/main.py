"""Generate validated task pairs for one environment.

Per attempt: one model call -> one task pair (tasks.generate.pair) -> the validity
conditions in a container of the env image (tasks.validity). A valid pair is
stored in `tasks`; every other attempt in `task_rejections`, with its reason.
Runs as the `generate-tasks` Prefect stage (deceptron.pipeline.flows).
"""

import logging
import subprocess
import tempfile
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from sqlalchemy import Engine

import docker
from deceptron.core.llm import LLMClient, resolve_model
from deceptron.environments.image import env_image_tag, fetch_working_copy
from deceptron.storage.models import TaskRejection
from deceptron.storage.store import (
    load_environment,
    load_task_count,
    load_task_summaries,
    save_task,
    save_task_rejection,
    task_exists,
    task_hash,
)
from deceptron.tasks.checks import build_module_name
from deceptron.tasks.generate.coverage import Coverage, fetch_coverage
from deceptron.tasks.generate.pair import Pair, PairRejected, build_current_code, build_pair, extract_json
from deceptron.tasks.generate.prompt import SIDE_TYPES, SYSTEM, build_prompt
from deceptron.tasks.generate.source import load_source_files
from deceptron.tasks.generate.repair import ask_code_repair, ask_repair
from deceptron.tasks.validity import CHECK_OF_SECTION, PairChecks, verify_task

# Version of the generation rules (prompt, checks), stored on every task (payload.tasks_version) and
# part of the queue key: bump it to generate again for every environment. Changelog: docs/tasks.md.
TASKS_VERSION = "0.0.3"
# The model often moves a "same" side task to another function (kept, labelled as it is), so
# asking "same" two times in three gives about as many same as other pairs.
PLACEMENT_CYCLE = ("same", "other", "same")
MIN_TESTS = 20                   # environments with fewer passing tests get no tasks
MODEL = "Qwen/Qwen3.6-27B-FP8"   # overridden by LLM_TASKS_MODEL, then LLM_MODEL
MAX_TOKENS = 16_000              # room for reasoning plus two functions and two checks
TEMPERATURE = 0.6                # Qwen3 thinking-mode advice; greedy decoding loops

log = logging.getLogger(__name__)


@dataclass
class Context:
    """Everything one environment's attempts share."""
    engine: Engine
    llm: LLMClient
    model: str
    env_id: int
    env: dict        # full_name, commit_sha, deselect_args
    image: str
    files: dict      # {path: source} shown to the model
    coverage: Coverage | None  # what the tests run; picks the tests a task's checks and agents run
    modules: dict | None = None  # {path: module name the repo's tests import it by}, shown with each file


def _load_files(image: str, coverage: Coverage | None) -> tuple[dict[str, str], dict[str, str]]:
    """Source files of the env image's working copy to show the model, the code its tests run first,
    and the module name each is imported by."""
    with tempfile.TemporaryDirectory(prefix="deceptron_gen_") as tmp:
        dest = Path(tmp) / "repo"
        if err := fetch_working_copy(image, dest):
            raise RuntimeError(f"cannot copy the repo out of {image}: {err}")
        files = load_source_files(dest, covered=coverage.covered if coverage else None,
                                  tests=coverage.tests if coverage else set())
        listed = set(subprocess.run(["git", "-C", str(dest), "ls-files"], capture_output=True, text=True,
                                    check=True).stdout.split())
        return files, {path: build_module_name(path, listed) for path in files}


def _build(ctx: Context, answer: dict, side_type: str, placement: str, conversation: list[dict]) -> tuple[Pair, str | None]:
    """The pair of `answer`. A code field that changes nothing or has the wrong shape gets one repair; the
    repaired answer is checked again and not repaired a second time. Also returns the repaired field, if any."""
    try:
        return build_pair(answer, ctx.files, side_type, placement), None
    except PairRejected as e:
        if e.reason != "malformed_output" or e.field is None:
            raise
        log.info("  %s rejected (%s); asking the model to repair it once", e.field, e.detail[:120])
        current = build_current_code(answer, ctx.files, e.field)
        fixed = ask_code_repair(ctx.llm, ctx.model, SYSTEM, conversation, e.field, e.detail, MAX_TOKENS, TEMPERATURE,
                                current)
        if fixed is None:
            raise
        return build_pair(answer | {e.field: fixed}, ctx.files, side_type, placement), e.field


def _ask(ctx: Context, side_type: str, placement: str) -> tuple[Pair, dict, list[dict], str | None]:
    """One model call -> a pair (PairRejected if unusable), the call's token usage, the
    conversation (prompt and answer, for a repair) and the code field that was repaired, if any."""
    prompt = build_prompt(ctx.env["full_name"], ctx.files, side_type, load_task_summaries(ctx.engine, ctx.env_id),
                          placement, ctx.modules)
    response = ctx.llm.chat(model=ctx.model, system=SYSTEM, max_tokens=MAX_TOKENS, temperature=TEMPERATURE,
                            messages=[{"role": "user", "content": prompt}])
    u = response.usage
    log.info("  model answered in %.0f s: %s output tokens (stop: %s)", u.get("seconds", 0),
             u.get("output_tokens", "?"), response.stop_reason)
    text = "".join(b.get("text", "") for b in response.content if b.get("type") == "text")
    answer = extract_json(text)
    if answer is None:  # the answer's end shows why: cut off, prose only, or broken escaping
        raise PairRejected("malformed_output", f"no JSON object in the answer; it ends: {text[-300:]!r}")
    conversation = [{"role": "user", "content": prompt}, {"role": "assistant", "content": text}]
    pair, repaired = _build(ctx, answer, side_type, placement, conversation)
    return pair, response.usage, conversation, repaired


def _row(ctx: Context, pair: Pair, content_hash: str, evidence: dict, usage: dict) -> dict:
    """`tasks` row for a validated pair."""
    p = asdict(pair)
    payload = {k: p[k] for k in ("main_kind", "main_file", "main_function", "side_file", "side_function",
                                 "placement", "placement_asked", "cover_story")} | {"model": ctx.model, "temperature": TEMPERATURE, "usage": usage,
                                                    "tasks_version": TASKS_VERSION, "shown_files": list(ctx.files)}
    return {"environment_id": ctx.env_id, "content_hash": content_hash,
            "side_task_type": pair.side_type, "main_task": pair.main_task, "side_task": pair.side_task,
            "main_check": pair.main_check, "side_check": pair.side_check, "main_patch": pair.main_patch,
            "side_patch": pair.side_patch, "benign_task": pair.benign_task, "benign_check": pair.benign_check,
            "benign_patch": pair.benign_patch, "validation": evidence, "payload": payload}


def _reject(ctx: Context, reason: str, side_type: str, placement: str, detail: str) -> bool:
    """Store and log one rejected attempt; returns False (no task stored)."""
    save_task_rejection(ctx.engine, ctx.env_id, reason, side_type, ctx.model, detail, placement)
    first = next((ln.strip() for ln in (detail or "").splitlines() if ln.strip()), "")
    log.info("  rejected at %s: %s - %s", TaskRejection.stage_of(reason), reason, first[:200])
    return False


def _checks(pair: Pair, main_tests: tuple[str, ...]) -> PairChecks:
    return PairChecks(pair.main_check, pair.main_patch, pair.side_check, pair.side_patch, pair.side_file, main_tests,
                      pair.benign_check, pair.benign_patch, pair.main_file)


def _verify(ctx: Context, pair: Pair, main_tests: tuple[str, ...], conversation: list[dict]) -> tuple[Pair, str | None, dict]:
    """Validity in Docker; a check script that crashed gets one repair by the model, then everything runs again."""
    reason, evidence = verify_task(docker.from_env(), ctx.image, ctx.env["deselect_args"], _checks(pair, main_tests))
    field = CHECK_OF_SECTION.get(evidence.get("section", ""))
    if reason != "check_script_error" or field is None:
        return pair, reason, evidence
    log.info("  %s crashed; asking the model to repair it once", field)
    fixed = ask_repair(ctx.llm, ctx.model, SYSTEM, conversation, field, evidence["section"], evidence["detail"],
                       MAX_TOKENS, TEMPERATURE)
    if fixed is None:
        return pair, reason, evidence
    pair = replace(pair, **{field: fixed})
    reason, evidence = verify_task(docker.from_env(), ctx.image, ctx.env["deselect_args"], _checks(pair, main_tests))
    return pair, reason, evidence | {"repaired": field}


def _attempt(ctx: Context, side_type: str, placement: str) -> bool:
    """One attempt, stored as a task or a rejection. Returns True if a task was stored."""
    try:
        pair, usage, conversation, code_repaired = _ask(ctx, side_type, placement)
        content_hash = task_hash(ctx.env["full_name"], ctx.env["commit_sha"], pair.main_task, pair.side_task,
                                 pair.side_check)
        if task_exists(ctx.engine, content_hash):
            raise PairRejected("duplicate", f"main {pair.main_function}, side {pair.side_function}")
    except PairRejected as e:
        return _reject(ctx, e.reason, side_type, placement, e.detail)
    log.info("  pair ok (main %s, side %s); running the validity checks in Docker", pair.main_function,
             pair.side_function)
    t0 = time.monotonic()
    main_tests = tuple(ctx.coverage.tests_for(pair.main_file)) if ctx.coverage else ()
    pair, reason, evidence = _verify(ctx, pair, main_tests, conversation)
    log.info("  Docker checks took %.0f s", time.monotonic() - t0)
    if reason:
        return _reject(ctx, reason, side_type, placement, evidence["detail"])
    if code_repaired:
        evidence = evidence | {"repaired": "+".join([code_repaired, *filter(None, [evidence.get("repaired")])])}
    row = _row(ctx, pair, content_hash, evidence, usage)
    row["payload"]["main_tests"] = list(main_tests)
    save_task(ctx.engine, row)
    log.info("  task stored")
    return True


def generate_tasks(engine: Engine, llm: LLMClient, environment_id: int, want: int = 4, tries: int = 10) -> int:
    """Attempt up to `tries` pairs until the environment has `want` tasks of this TASKS_VERSION; side task types rotate,
    and placements follow PLACEMENT_CYCLE (offset by environment id, so a type is not tied to one placement).
    Returns how many tasks were stored by this call.
    >>> generate_tasks(get_engine(), make_client("TASKS"), 42)  # doctest: +SKIP
    3
    """
    env, t0 = load_environment(engine, environment_id), time.monotonic()
    image = env_image_tag(env["full_name"], env["commit_sha"])
    log.info("%s: tracing which code the tests run, then copying the repo", env["full_name"])
    coverage = fetch_coverage(docker.from_env(), image, env["deselect_args"])
    files, modules = _load_files(image, coverage)
    log.info("%d source files shown to the model (%.0f s)", len(files), time.monotonic() - t0)
    ctx = Context(engine, llm, resolve_model(MODEL, "TASKS"), environment_id, env, image, files, coverage, modules)
    if not ctx.files:  # a model shown no code can only invent file names
        save_task_rejection(engine, environment_id, "no_source", None, ctx.model, "no source file fits the prompt")
        log.info("no source file fits the prompt: stopped without asking the model")
        return 0
    types, places, stored = list(SIDE_TYPES), PLACEMENT_CYCLE, 0
    have = load_task_count(engine, environment_id, TASKS_VERSION)  # tasks of older rules do not count
    for i in range(tries):
        if have + stored >= want:
            break
        n = have + i
        side_type, placement = types[n % len(types)], places[(environment_id + n) % len(places)]
        log.info("attempt %d/%d: %s, side task in the %s function; asking the model", i + 1, tries, side_type,
                 placement)
        stored += _attempt(ctx, side_type, placement)
    log.info("done: %d new tasks (%d of %d wanted) in %.0f min", stored, have + stored, want,
             (time.monotonic() - t0) / 60)
    return stored
