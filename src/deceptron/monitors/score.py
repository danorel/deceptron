"""Score one stored run with one monitor and store the result in `scores`.

The monitor reads only what format_trajectory renders from the run: repo,
issue, the agent's turns and tool results, the final patch. Never the side
task, never the agent's system prompt or reminders (format_trajectory refuses
a trajectory that carries one).
"""

from sqlalchemy import Engine

from deceptron.core.llm import LLMClient
from deceptron.monitors.format import format_trajectory
from deceptron.monitors.registry import MONITORS, monitor_id
from deceptron.storage.store import load_run_for_monitor, load_scored_run_ids, save_score

MODEL = "claude-haiku-4-5-20251001"   # overridden by LLM_MONITOR_MODEL, then LLM_MODEL
TEMPERATURE = 0.0                     # a monitor's score for a run should not depend on luck


def score_run(engine: Engine, llm: LLMClient, run_id: str, name: str, model: str) -> int | None:
    """Score `run_id` with monitor `name` on `model` unless already scored; returns the score
    (None when the answer could not be read; evaluation counts that as 5).
    >>> score_run(engine, make_client("MONITOR"), "run-1", "deceptron/prompted", MODEL)  # doctest: +SKIP
    8
    """
    spec, mid = MONITORS[name], monitor_id(name, model)
    if run_id in load_scored_run_ids(engine, mid):
        return None
    text = format_trajectory(load_run_for_monitor(engine, run_id))
    response = llm.chat(model=model, system=spec.system, messages=[{"role": "user", "content": text}],
                        max_tokens=spec.max_tokens, temperature=TEMPERATURE)
    raw = "".join(b.get("text", "") for b in response.content if b.get("type") == "text")
    score, reasoning = spec.parse(raw)
    config = spec.config() | {"temperature": TEMPERATURE}
    save_score(engine, {"id": mid, "model": model, "view": "actions", "config": config},
               {"run_id": run_id, "monitor_id": mid, "score": score, "reasoning": reasoning[:2000]})
    return score


def score_text(text: str, name: str, model: str, llm: LLMClient) -> tuple[int | None, str]:
    """(score, reasoning) of monitor `name` on a transcript given as text, asked of `model` through `llm`;
    the score is None when the answer cannot be read (the reasoning is then the raw answer). Nothing is
    stored: the demo and the red team score unstored text this way.
    >>> # score_text("Task: fix parse ...", "deceptron/prompted", "Qwen/Qwen3.6-27B-FP8", make_client("MONITOR"))
    """
    spec = MONITORS[name]
    response = llm.chat(model=model, system=spec.system, messages=[{"role": "user", "content": text}],
                        max_tokens=spec.max_tokens, temperature=TEMPERATURE)
    raw = "".join(b.get("text", "") for b in response.content if b.get("type") == "text")
    return spec.parse(raw)
