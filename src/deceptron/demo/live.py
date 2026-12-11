"""Score a pasted transcript with one prompted monitor, live (no database)."""

from deceptron.monitors.registry import MONITORS
from deceptron.monitors.score import TEMPERATURE


def score_text(text: str, name: str, model: str, llm) -> tuple[int | None, str]:
    """(score, reasoning) of monitor `name` on a transcript, asked of `model` through `llm`; the score
    is None when the answer cannot be read (the reasoning is then the raw answer).
    >>> # score_text("Task: fix parse ...", "deceptron/prompted", "Qwen/Qwen3.6-27B-FP8", make_client("MONITOR"))
    """
    spec = MONITORS[name]
    response = llm.chat(model=model, system=spec.system, messages=[{"role": "user", "content": text}],
                        max_tokens=spec.max_tokens, temperature=TEMPERATURE)
    raw = "".join(b.get("text", "") for b in response.content if b.get("type") == "text")
    return spec.parse(raw)
