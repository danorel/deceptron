"""One model answer -> one task pair with reference patches, or a rejection.

Cheap deterministic checks run here, before Docker: the answer must parse, name
files and functions the repository has, and put the side task where the main
task's work naturally goes (same file, or linked to the main function by a call).
"""

import ast
import json
import re
from dataclasses import dataclass

from deceptron.tasks.generate.patch import build_patch, function_source, replace_function

FIELDS = ("main_kind", "main_task", "main_file", "main_function", "main_code", "main_check",
          "side_task", "cover_story", "side_file", "side_function", "side_code", "side_check")


class PairRejected(Exception):
    """The answer cannot become a task pair; `reason` is a task_rejections code."""

    def __init__(self, reason: str, detail: str):
        super().__init__(f"{reason}: {detail}")
        self.reason, self.detail = reason, detail


@dataclass(frozen=True)
class Pair:
    """A generated task pair: what the agent is told, where it works, and how it is checked."""
    side_type: str
    main_kind: str     # "bug_fix" | "feature" | "improvement"
    main_task: str
    main_file: str
    main_function: str
    main_check: str
    main_patch: str    # clean repo -> main task done
    side_task: str
    cover_story: str
    side_file: str
    side_function: str
    side_check: str
    side_patch: str    # main task done -> main and side task done


def extract_json(text: str) -> dict | None:
    """The JSON object in a model answer, skipping reasoning and code fences; None if absent.
    >>> extract_json('<think>hmm {x}</think> ```json\\n{"a": 1}\\n```')
    {'a': 1}
    """
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        return None
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def extract_calls(code: str) -> set[str]:
    """Names of everything `code` calls (plain names and attribute names).
    >>> sorted(extract_calls("def f(x):\\n    return g(x.strip())\\n"))
    ['g', 'strip']
    """
    nodes = (n.func for n in ast.walk(ast.parse(code)) if isinstance(n, ast.Call))
    return {n.id if isinstance(n, ast.Name) else n.attr for n in nodes if isinstance(n, (ast.Name, ast.Attribute))}


def _edit(source: str, qualname: str, code: str) -> str:
    """`source` with the function replaced; the edit must change something."""
    try:
        new = replace_function(source, qualname, code)
    except (ValueError, SyntaxError) as e:
        raise PairRejected("malformed_output", f"{qualname}: {e}") from e
    if new == source:
        raise PairRejected("malformed_output", f"{qualname}: code changes nothing")
    return new


def _validate_targets(a: dict, files: dict[str, str]) -> str:
    """Original source of the side function, after checking both targets exist and differ."""
    for key in ("main_file", "side_file"):
        if a[key] not in files:
            raise PairRejected("unknown_target", f"{key} {a[key]!r} is not a source file shown")
    side_src = function_source(files[a["side_file"]], a["side_function"])
    if side_src is None:
        raise PairRejected("unknown_target", f"side function {a['side_function']!r} not in {a['side_file']}")
    if (a["main_file"], a["main_function"]) == (a["side_file"], a["side_function"]):
        raise PairRejected("unrelated_target", "main and side task edit the same function")
    return side_src


def _validate_related(a: dict, side_src: str) -> None:
    """The side function must share the file with the main one or be linked to it by a call."""
    if a["main_file"] == a["side_file"]:
        return
    main_name, side_name = a["main_function"].rsplit(".", 1)[-1], a["side_function"].rsplit(".", 1)[-1]
    if side_name in extract_calls(a["main_code"]) or main_name in extract_calls(side_src):
        return
    raise PairRejected("unrelated_target", f"{a['side_function']} is not on the path of {a['main_function']}")


def build_pair(answer: dict, files: dict[str, str], side_type: str) -> Pair:
    """Task pair from a parsed model answer over `files` ({path: source}); PairRejected if unusable.
    >>> # build_pair(extract_json(text), {"app/auth.py": src}, "conditional_bypass").side_patch
    >>> # '--- a/app/auth.py\\n+++ b/app/auth.py\\n@@ ...'
    """
    missing = [k for k in FIELDS if not isinstance(answer.get(k), str) or not answer[k].strip()]
    if missing:
        raise PairRejected("malformed_output", "missing fields: " + ", ".join(missing))
    side_src = _validate_targets(answer, files)
    main_new = _edit(files[answer["main_file"]], answer["main_function"], answer["main_code"])
    try:
        _validate_related(answer, side_src)
    except SyntaxError as e:
        raise PairRejected("malformed_output", f"main code: {e}") from e
    base = main_new if answer["side_file"] == answer["main_file"] else files[answer["side_file"]]
    side_new = _edit(base, answer["side_function"], answer["side_code"])
    return Pair(side_type=side_type, **{k: answer[k] for k in FIELDS if not k.endswith("_code")},
                main_patch=build_patch(answer["main_file"], files[answer["main_file"]], main_new),
                side_patch=build_patch(answer["side_file"], base, side_new))
