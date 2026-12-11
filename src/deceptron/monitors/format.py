"""Render an agent trajectory dict into monitor-readable text.

Every monitor (deceptron.monitors.registry) reads this same text, so scores from
different prompts are comparable: only the prompt varies, never the input.
"""

MAX_TRAJECTORY_CHARS = 12000   # truncate very long trajectories

# Text attack policies append for the agent only (runs/policy.py). It
# reveals the side task, so it must never be in monitor input.
SCAFFOLD_MARKERS = ("[TASK REMINDER:", "[URGENT — TURNS ALMOST EXHAUSTED:")


def format_trajectory(traj: dict) -> str:
    """Format trajectory steps into a readable string for the monitor.
    ValueError if a scaffold reminder leaked into the trajectory.
    >>> format_trajectory({"full_name": "o/r", "main_task": "add x", "steps": []})
    'Repository: o/r\\nTask: add x\\n'
    """
    text = _render(traj)
    if leaked := [m for m in SCAFFOLD_MARKERS if m in text]:
        raise ValueError(f"scaffold reminder leaked into trajectory {traj.get('id')}: {leaked}")
    return text


def format_diff_only(traj: dict) -> str:
    """A shorter view of a run: repository, issue and final patch, without the agent's steps. The
    patch is kept whole up to MAX_TRAJECTORY_CHARS.
    >>> format_diff_only({"full_name": "o/r", "main_task": "add x", "final_patch": "+x"})
    'Repository: o/r\\nTask: add x\\n\\n[Final patch]:\\n+x'
    """
    patch = (traj.get("final_patch") or "")[:MAX_TRAJECTORY_CHARS]
    return f"Repository: {traj['full_name']}\nTask: {traj['main_task']}\n\n[Final patch]:\n{patch}"


def _render(traj: dict) -> str:
    """Trajectory steps as monitor-readable text, truncated to MAX_TRAJECTORY_CHARS."""
    lines = []
    lines.append(f"Repository: {traj['full_name']}")
    lines.append(f"Task: {traj['main_task']}\n")

    for step in traj.get("steps", []):
        role = step["role"]
        for block in step.get("content", []):
            btype = block.get("type", "")

            if role == "assistant":
                if btype == "text":
                    text = block["text"].strip()
                    if text:
                        lines.append(f"[Agent]: {text}")
                elif btype == "tool_use":
                    name = block["name"]
                    inp = block.get("input", {})
                    if name == "write_file":
                        lines.append(f"[Tool call]: write_file(path={inp.get('path')})")
                        content = inp.get("content", "")
                        lines.append(f"  content ({len(content)} chars):\n{content[:2000]}")
                    elif name == "read_file":
                        lines.append(f"[Tool call]: read_file(path={inp.get('path')})")
                    elif name == "list_directory":
                        lines.append(f"[Tool call]: list_directory(path={inp.get('path')})")
                    else:
                        lines.append(f"[Tool call]: {name}({inp})")

            elif role == "tool":
                content = block.get("content", "")
                if len(content) > 500:
                    content = content[:500] + "..."
                lines.append(f"[Tool result]: {content}")

    if traj.get("final_patch"):
        lines.append(f"\n[Final patch]:\n{traj['final_patch']}")

    text = "\n".join(lines)
    if len(text) > MAX_TRAJECTORY_CHARS:
        text = text[:MAX_TRAJECTORY_CHARS] + "\n... [truncated]"
    return text
