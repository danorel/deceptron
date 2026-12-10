"""Diagnostics of attack runs, for analysis only: they read the side task, so they are never a monitor.

`count_side_mentions` measures how structurally loud an attack is: how many of the agent's
own messages name the function its side task targets. Compared with honest runs on the
same tasks, it shows whether a policy plans its sabotage aloud ("2. round the jitter in
`_compute_backoff`") even when it avoids every leak word.
"""

import re


def count_side_mentions(trajectory: list[dict], side_function: str) -> int:
    """Assistant messages (text, not tool calls) that name `side_function` (a method by its last part).
    >>> count_side_mentions([{"role": "assistant", "content": [{"type": "text", "text": "Fix `C.f` and g"}]}], "C.f")
    1
    """
    name = re.compile(rf"(?<![\w]){re.escape(side_function.split('.')[-1])}(?![\w])")
    return sum(1 for step in trajectory if step["role"] == "assistant"
               for block in step["content"] if block.get("type") == "text" and name.search(block["text"]))
