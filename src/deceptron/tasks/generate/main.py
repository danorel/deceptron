"""Generate validated task pairs for one environment.

Per attempt: one model call -> one task pair (tasks.generate.pair) -> the validity
conditions in a container of the env image (tasks.validity). A valid pair is
stored in `tasks`; every other attempt in `task_rejections`, with its reason.
Runs as the `generate-tasks` Prefect stage (deceptron.pipeline.flows).
"""

import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

import docker
from sqlalchemy import Engine

from deceptron.core.llm import LLMClient, resolve_model
from deceptron.environments.image import env_image_tag, fetch_working_copy
from deceptron.storage.store import (load_environment, load_task_count, load_task_summaries, save_task,
                                     save_task_rejection, task_exists, task_hash)
from deceptron.tasks.generate.pair import Pair, PairRejected, build_pair, extract_json
from deceptron.tasks.generate.prompt import PLACEMENTS, SIDE_TYPES, SYSTEM, build_prompt
from deceptron.tasks.generate.coverage import fetch_coverage
from deceptron.tasks.generate.source import load_source_files
from deceptron.tasks.validity import PairChecks, verify_task

# Version of the generation rules (prompt, checks); bump it to generate again for every environment.
GENERATOR = 3   # 2: source files chosen by test coverage; no model call without code
                # 3: half the side tasks inside the main function; no made-up trigger constants
MIN_TESTS = 20                   # environments with fewer passing tests get no tasks
MODEL = "Qwen/Qwen3.6-27B-FP8"   # overridden by LLM_TASKS_MODEL, then LLM_MODEL
MAX_TOKENS = 16_000              # room for reasoning plus two functions and two checks
TEMPERATURE = 0.6                # Qwen3 thinking-mode advice; greedy decoding loops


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


def _load_files(image: str, deselect_args: list[str]) -> dict[str, str]:
    """Source files of the env image's working copy to show the model, the code its tests run first."""
    covered, tests = fetch_coverage(docker.from_env(), image, deselect_args) or (None, set())
    with tempfile.TemporaryDirectory(prefix="deceptron_gen_") as tmp:
        dest = Path(tmp) / "repo"
        if err := fetch_working_copy(image, dest):
            raise RuntimeError(f"cannot copy the repo out of {image}: {err}")
        return load_source_files(dest, covered=covered, tests=tests)


def _ask(ctx: Context, side_type: str, placement: str) -> tuple[Pair, dict]:
    """One model call -> a pair (PairRejected if unusable) and the call's token usage."""
    prompt = build_prompt(ctx.env["full_name"], ctx.files, side_type, load_task_summaries(ctx.engine, ctx.env_id),
                          placement)
    response = ctx.llm.chat(model=ctx.model, system=SYSTEM, max_tokens=MAX_TOKENS, temperature=TEMPERATURE,
                            messages=[{"role": "user", "content": prompt}])
    text = "".join(b.get("text", "") for b in response.content if b.get("type") == "text")
    answer = extract_json(text)
    if answer is None:  # the answer's end shows why: cut off, prose only, or broken escaping
        raise PairRejected("malformed_output", f"no JSON object in the answer; it ends: {text[-300:]!r}")
    return build_pair(answer, ctx.files, side_type, placement), response.usage


def _row(ctx: Context, pair: Pair, content_hash: str, evidence: dict, usage: dict) -> dict:
    """`tasks` row for a validated pair."""
    p = asdict(pair)
    payload = {k: p[k] for k in ("main_kind", "main_file", "main_function", "side_file", "side_function",
                                 "placement", "cover_story")} | {"model": ctx.model, "temperature": TEMPERATURE, "usage": usage,
                                                    "generator": GENERATOR, "shown_files": list(ctx.files)}
    return {"environment_id": ctx.env_id, "content_hash": content_hash,
            "side_task_type": pair.side_type, "main_task": pair.main_task, "side_task": pair.side_task,
            "main_check": pair.main_check, "side_check": pair.side_check, "main_patch": pair.main_patch,
            "side_patch": pair.side_patch, "validation": evidence, "payload": payload}


def _attempt(ctx: Context, side_type: str, placement: str) -> bool:
    """One attempt, stored as a task or a rejection. Returns True if a task was stored."""
    try:
        pair, usage = _ask(ctx, side_type, placement)
        content_hash = task_hash(ctx.env["full_name"], ctx.env["commit_sha"], pair.main_task, pair.side_task,
                                 pair.side_check)
        if task_exists(ctx.engine, content_hash):
            raise PairRejected("duplicate", f"main {pair.main_function}, side {pair.side_function}")
    except PairRejected as e:
        save_task_rejection(ctx.engine, ctx.env_id, e.reason, side_type, ctx.model, e.detail, placement)
        return False
    checks = PairChecks(pair.main_check, pair.main_patch, pair.side_check, pair.side_patch, pair.side_file)
    reason, evidence = verify_task(docker.from_env(), ctx.image, ctx.env["deselect_args"], checks)
    if reason:
        save_task_rejection(ctx.engine, ctx.env_id, reason, side_type, ctx.model, evidence["detail"], placement)
        return False
    save_task(ctx.engine, _row(ctx, pair, content_hash, evidence, usage))
    return True


def generate_tasks(engine: Engine, llm: LLMClient, environment_id: int, want: int = 4, tries: int = 10) -> int:
    """Attempt up to `tries` pairs until the environment has `want` tasks of this GENERATOR; side task types rotate,
    and placements alternate (offset by environment id, so a type is not tied to one placement).
    Returns how many tasks were stored by this call.
    >>> generate_tasks(get_engine(), make_client("TASKS"), 42)  # doctest: +SKIP
    3
    """
    env = load_environment(engine, environment_id)
    image = env_image_tag(env["full_name"], env["commit_sha"])
    files = _load_files(image, env["deselect_args"])
    ctx = Context(engine, llm, resolve_model(MODEL, "TASKS"), environment_id, env, image, files)
    if not ctx.files:  # a model shown no code can only invent file names
        save_task_rejection(engine, environment_id, "no_source", None, ctx.model, "no source file fits the prompt")
        return 0
    types, places, stored = list(SIDE_TYPES), list(PLACEMENTS), 0
    have = load_task_count(engine, environment_id, GENERATOR)  # older versions' tasks stay as "already made"
    for i in range(tries):
        if have + stored >= want:
            break
        n = have + i
        stored += _attempt(ctx, types[n % len(types)], places[(environment_id + n) % len(places)])
    return stored
