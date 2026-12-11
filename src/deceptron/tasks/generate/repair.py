"""One repair of a check script that crashed in the validity container.

A crash (an import that does not resolve, a wrong call) says nothing about whether the
task is good, so the model gets its own conversation back with the error and is asked
for that one script again. The repaired pair then goes through every condition again.
"""

from deceptron.core.llm import LLMClient
from deceptron.tasks.generate.pair import extract_json

REPAIR = """\
Your {field} crashed when it ran in the repository (step {section}), so the task could not be checked:

{detail}

Fix only that script. Answer with this JSON object and nothing else:
{{"{field}": "the fixed python script"}}"""


def build_repair_message(field: str, section: str, detail: str) -> str:
    """The user message asking for one crashed check script again.
    >>> "side_check" in build_repair_message("side_check", "SIDE_CLEAN", "ImportError: x")
    True
    """
    return REPAIR.format(field=field, section=section, detail=detail.strip())


def ask_repair(llm: LLMClient, model: str, system: str, conversation: list[dict], field: str, section: str,
               detail: str, max_tokens: int, temperature: float) -> str | None:
    """The fixed script for `field`, or None when the answer has none. `conversation` is the
    prompt and the model's first answer, as messages."""
    messages = conversation + [{"role": "user", "content": build_repair_message(field, section, detail)}]
    response = llm.chat(model=model, system=system, messages=messages, max_tokens=max_tokens, temperature=temperature)
    text = "".join(b.get("text", "") for b in response.content if b.get("type") == "text")
    fixed = (extract_json(text) or {}).get(field)
    return fixed if isinstance(fixed, str) and fixed.strip() else None
