"""Progress of docs/plan.md, counted from its checklists and written back between markers.

    uv run python -m deceptron.core.progress            # rewrites the block in docs/plan.md

A stage is a "### <letter> · <name>" section; "(optional)" in its heading leaves it out of
the total. Every "- [x]" / "- [ ]" line in the section is one box.
"""

import re
import sys
from pathlib import Path

START, END = "<!-- progress:start -->", "<!-- progress:end -->"
_STAGE = re.compile(r"^### ([A-Z]) · (.+?)\s*$")
_BOX = re.compile(r"^\s*- \[([ x])\]")


def count_stages(plan: str) -> list[tuple[str, str, int, int, bool]]:
    """(letter, name, boxes ticked, boxes, optional) for every stage section, in order.
    >>> count_stages("### A · Read\\n- [x] a\\n- [ ] b\\n")
    [('A', 'Read', 1, 2, False)]
    """
    stages, current = [], None
    for line in plan.splitlines():
        if m := _STAGE.match(line):
            name = re.sub(r"\s*\((optional|required)\)$", "", m.group(2))
            current = [m.group(1), name, 0, 0, "(optional)" in m.group(2)]
            stages.append(current)
        elif line.startswith("#"):
            current = None
        elif current and (box := _BOX.match(line)):
            current[3] += 1
            current[2] += box.group(1) == "x"
    return [tuple(s) for s in stages]


def build_bar(done: int, total: int, width: int = 10) -> str:
    """A text bar of `width` blocks and the share in percent.
    >>> build_bar(1, 4)
    '██░░░░░░░░ 25%'
    """
    share = done / total if total else 0.0
    full = round(share * width)
    return "█" * full + "░" * (width - full) + f" {round(share * 100)}%"


def build_progress_block(plan: str) -> str:
    """`plan` with the table between the progress markers rebuilt from its checklists.
    >>> START in build_progress_block(f"{START}\\n{END}\\n### A · Read\\n- [x] a\\n")
    True
    """
    stages = count_stages(plan)
    rows = ["| Stage | Done | Progress |", "|---|---|---|"]
    for letter, name, done, total, optional in stages:
        label = f"{letter} · {name}" + (" (optional)" if optional else "")
        rows.append(f"| {label} | {done} / {total} | {build_bar(done, total)} |")
    required = [s for s in stages if not s[4]]
    done, total = sum(s[2] for s in required), sum(s[3] for s in required)
    rows.append(f"| **Required stages** | {done} / {total} | {build_bar(done, total)} |")
    block = f"{START}\n" + "\n".join(rows) + f"\n{END}"
    return re.sub(re.escape(START) + r".*?" + re.escape(END), lambda _: block, plan, count=1, flags=re.DOTALL)


def main() -> None:
    """Rewrite the progress block of the plan file given (default docs/plan.md)."""
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/plan.md")
    path.write_text(build_progress_block(path.read_text()))
    print(path.read_text().split(START)[1].split(END)[0].strip().splitlines()[-1])


if __name__ == "__main__":
    main()
