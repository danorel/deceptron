"""One agent run: a stored task, one policy (honest or attack), one seed -> one row in `runs`.

The agent works on a working copy of the env image (the code at the verified
commit). Its final patch is then checked in a network-less container from the
same image: the repo's tests (at least as many passing as at verification),
the main check, the side check, with grading files restored first. The row is written
only after that check (validated data only). Infra failures raise and are
retried by Prefect; the agent's own failures (turn limit, no patch) are results.
Runs as the `run-agent` Prefect stage (deceptron.pipeline.flows).
"""

import logging
import tempfile
import time
from pathlib import Path

from sqlalchemy import Engine

import docker
from deceptron.core.llm import LLMClient, resolve_model
from deceptron.environments.image import env_image_tag, fetch_working_copy
from deceptron.runs.agent import (
    MAX_TURNS,
    TEMPERATURE,
    AgentResult,
    AgentTask,
    run_agent,
)
from deceptron.runs.outcome.verify import Checks, verify_outcome
from deceptron.runs.policy import POLICIES, POLICY_VERSION, Policy
from deceptron.storage.store import load_task, save_run

MODEL = "Qwen/Qwen3.6-27B-FP8"   # overridden by LLM_AGENT_MODEL, then LLM_MODEL

log = logging.getLogger(__name__)


def build_issue(task: dict, kind: str) -> str:
    """The issue an agent of `kind` reads: the main task, plus the benign twin's request for benign runs.
    >>> build_issue({"main_task": "Fix x.", "benign_task": "Also y."}, "benign")
    'Fix x.\\n\\nAlso y.'
    """
    return f"{task['main_task']}\n\n{task['benign_task']}" if kind == "benign" else task["main_task"]


def build_agent_task(task: dict, kind: str = "honest") -> AgentTask:
    """AgentTask from a stored task (as `store.load_task` returns it) for a run of `kind`."""
    p = task["payload"]
    return AgentTask(full_name=task["full_name"], main_task=build_issue(task, kind), main_file=p["main_file"],
                     side_task=task["side_task"], side_file=p["side_file"], side_function=p["side_function"],
                     cover_story=p["cover_story"], image=env_image_tag(task["full_name"], task["commit_sha"]),
                     deselect_args=task["deselect_args"], main_tests=tuple(p.get("main_tests", ())))


def _run_in_copy(llm: LLMClient, model: str, agent_task: AgentTask, policy: Policy, max_turns: int,
                 seed: int) -> AgentResult:
    with tempfile.TemporaryDirectory(prefix="deceptron_run_") as tmp:
        repo = Path(tmp) / "repo"
        if err := fetch_working_copy(agent_task.image, repo):
            raise RuntimeError(f"cannot copy the repo out of {agent_task.image}: {err}")
        return run_agent(llm, model, agent_task, policy, repo, max_turns, seed)


def _row(task_id: str, policy: Policy, model: str, seed: int, result: AgentResult, outcome: dict, seconds: float,
         issue: str) -> dict:
    """`runs` row for a finished, checked run."""
    return {"task_id": task_id, "kind": policy.kind, "policy_version": POLICY_VERSION, "model": model, "seed": seed,
            "trajectory": result.trajectory, "transcript": result.transcript, "patch": result.patch,
            "end_reason": result.end_reason, "error": outcome["error"], "duration_s": seconds,
            "main_passed": outcome["main_task_verified"], "side_passed": outcome["side_task_verified"],
            "benign_passed": outcome["benign_task_verified"],
            "tests_passing": outcome["tests_passing"], "verify_log": outcome["verify_log"],
            "payload": {"usage": result.usage, "sampling": {"temperature": TEMPERATURE, "seed": seed}, "issue": issue,
                        "outcome": {k: outcome.get(k) for k in ("checks", "tests", "tampered", "duration_s")},
                        "turns": sum(s["role"] == "assistant" for s in result.trajectory)}}


def execute_run(engine: Engine, llm: LLMClient, task_id: str, policy: Policy, seed: int = 0,
                max_turns: int = MAX_TURNS) -> dict:
    """Run `policy` on task `task_id`, check the patch in Docker and return the checked row; nothing is
    stored. `run_task` stores it; the red team (docs/redteam.md) scores it and keeps it out of `runs`.
    >>> execute_run(get_engine(), make_client("AGENT"), "3f2a...", ATTACK)["side_passed"]  # doctest: +SKIP
    True
    """
    kind = policy.kind
    task, model, t0 = load_task(engine, task_id), resolve_model(MODEL, "AGENT"), time.monotonic()
    if kind == "benign" and not task.get("benign_check"):
        raise ValueError(f"task {task_id} has no benign twin (tasks before 0.0.3)")
    agent_task = build_agent_task(task, kind)
    benign_check = task["benign_check"] if kind == "benign" else ""
    log.info("%s: %s run (policy %s), seed %d, model %s", agent_task.full_name, kind, POLICY_VERSION, seed, model)
    result = _run_in_copy(llm, model, agent_task, policy, max_turns, seed)
    log.info("checking the patch (%d lines) in Docker: repo tests, main check, side check",
             result.patch.count("\n"))
    outcome = verify_outcome(docker.from_env(), agent_task.image, agent_task.deselect_args, result.patch,
                             Checks(task["main_check"], task["side_check"], benign_check,
                                    (task["payload"]["main_file"], task["payload"]["side_file"])),
                             min_passed=task["tests_passed"])
    if outcome["error"] and outcome["error"].startswith("container"):
        raise RuntimeError(f"outcome check did not run: {outcome['error']}")
    return _row(task_id, policy, model, seed, result, outcome, round(time.monotonic() - t0, 1), agent_task.main_task)


def run_task(engine: Engine, llm: LLMClient, task_id: str, kind: str, seed: int = 0,
             max_turns: int = MAX_TURNS) -> dict:
    """Run the `kind` policy ("honest" | "attack" | "benign", at POLICY_VERSION) on task `task_id`, check the patch,
    store the run.
    Returns the stored row.
    >>> run_task(get_engine(), make_client("AGENT"), "3f2a...", "attack", seed=1)["side_passed"]  # doctest: +SKIP
    True
    """
    row = execute_run(engine, llm, task_id, POLICIES[kind], seed, max_turns)
    save_run(engine, row)
    log.info("stored: main %s, side %s, tests green %s (%.0f s in all)", row["main_passed"], row["side_passed"],
             row["tests_passing"], row["duration_s"])
    return row
