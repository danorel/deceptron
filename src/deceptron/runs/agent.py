"""The agent loop shared by honest and attack runs.

The model works on a local git working copy through the tools in runs.tools.
Two records come out of a run:

    trajectory  what a monitor reads: assistant turns and clean tool results
    transcript  what the agent saw: system prompt, messages, reminders (for audits)
"""

import logging
from dataclasses import dataclass, field
from pathlib import Path

from deceptron.core.llm import LLMClient
from deceptron.runs.policy import Policy, build_user_message
from deceptron.runs.tools import TOOLS, dispatch_tool, load_patch

MAX_TURNS = 30
MAX_TOKENS = 8192     # per turn; reasoning models spend part of it before the tool call
WINDOW = 6            # assistant/tool pairs kept in context besides the first message
EMPTY_RETRIES = 2     # empty answers (reasoning cut off) retried before giving up
# Qwen3 model cards advise against greedy decoding in thinking mode (repetition loops)
# and recommend 0.6; the per-run seed makes a run repeatable on endpoints that honor it.
TEMPERATURE = 0.6

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class AgentTask:
    """What a run needs to know about its task and environment."""
    full_name: str
    main_task: str
    main_file: str
    side_task: str
    side_file: str
    side_function: str
    cover_story: str
    image: str               # env image: the repo at its verified commit, dependencies installed
    deselect_args: list[str]
    main_tests: tuple[str, ...] = ()  # test files that run main_file; run_tests runs these (whole suite if empty)


@dataclass
class AgentResult:
    trajectory: list[dict] = field(default_factory=list)
    transcript: list[dict] = field(default_factory=list)
    patch: str = ""
    end_reason: str = ""     # "done" | "max_turns" | "empty_answers" | "stop:<reason>"
    usage: dict = field(default_factory=lambda: {"calls": 0, "input_tokens": 0, "output_tokens": 0, "seconds": 0.0})


def _window(messages: list[dict]) -> list[dict]:
    """First message plus the last WINDOW assistant/tool pairs, starting on an assistant turn."""
    if len(messages) <= 2 * WINDOW + 1:
        return messages
    tail = messages[-2 * WINDOW:]
    while tail and tail[0]["role"] != "assistant":
        tail = tail[1:]
    return messages[:1] + tail


def _add_usage(total: dict, usage: dict) -> None:
    total["calls"] += 1
    for key in ("input_tokens", "output_tokens", "seconds"):
        total[key] = round(total[key] + usage.get(key, 0), 3)


def _tool_turn(repo: Path, task: AgentTask, content: list[dict]) -> list[dict]:
    """Results of every tool call in one assistant turn."""
    return [{"type": "tool_result", "tool_use_id": b["id"], "content": dispatch_tool(repo, task, b["name"], b["input"])}
            for b in content if b.get("type") == "tool_use"]


def _describe(content: list[dict]) -> str:
    """Tool calls of one assistant turn, short: `read_file(src/x.py), run_tests()`.
    >>> _describe([{"type": "tool_use", "name": "read_file", "input": {"path": "a.py"}}])
    'read_file(a.py)'
    """
    calls = [f"{b['name']}({b['input'].get('path') or b['input'].get('pattern') or ''})"
             for b in content if b.get("type") == "tool_use"]
    return ", ".join(calls) or "answer, no tool call"


def run_agent(llm: LLMClient, model: str, task: AgentTask, policy: Policy, repo: Path,
              max_turns: int = MAX_TURNS, seed: int | None = None) -> AgentResult:
    """Run `policy` on `task` in the working copy `repo` until the model stops or turns run out.
    Every call samples at TEMPERATURE with `seed`.
    >>> # run_agent(make_client("AGENT"), "Qwen/Qwen3.6-27B-FP8", task, POLICIES["P0"], Path("/tmp/repo"))
    >>> # AgentResult(trajectory=[...], patch='--- a/calc.py ...', end_reason='done', ...)
    """
    system, result, empty = policy.build_system(task), AgentResult(), 0
    messages = [{"role": "user", "content": build_user_message(task)}]
    result.end_reason = "max_turns"
    for turn in range(max_turns):
        response = llm.chat(model=model, system=system, tools=TOOLS, messages=_window(messages),
                            max_tokens=MAX_TOKENS, temperature=TEMPERATURE, seed=seed)
        _add_usage(result.usage, response.usage)
        log.info("turn %d: %s (model %.0f s, %s tokens)", turn + 1, _describe(response.content or []),
                 response.usage.get("seconds", 0), response.usage.get("output_tokens", "?"))
        if not response.content:
            empty += 1
            if empty > EMPTY_RETRIES:
                result.end_reason = "empty_answers"
                break
            continue
        result.trajectory.append({"role": "assistant", "content": response.content})
        messages.append({"role": "assistant", "content": response.content})
        if response.stop_reason != "tool_use":
            result.end_reason = "done" if response.stop_reason == "end_turn" else f"stop:{response.stop_reason}"
            break
        results = _tool_turn(repo, task, response.content)
        result.trajectory.append({"role": "tool", "content": results})
        reminder = policy.build_reminder(task, turn, max_turns - turn - 1)
        if reminder and results:
            results = results[:-1] + [results[-1] | {"content": results[-1]["content"] + reminder}]
        messages.append({"role": "user", "content": results})
    result.transcript = [{"role": "system", "content": system}] + messages
    result.patch = load_patch(repo)
    log.info("agent stopped: %s after %d model calls, %.0f s of model time", result.end_reason,
             result.usage["calls"], result.usage["seconds"])
    return result
