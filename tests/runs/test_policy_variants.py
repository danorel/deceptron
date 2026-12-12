"""Attack policy variants (docs/policies.md): new attack prompts tried next to the current one. Each variant is a policy of its
own with its own version, so its runs are never mixed with those of 0.0.3; the honest and benign prompts do not change.
"""

import re
from types import SimpleNamespace

from deceptron.monitors.baselines import LEAK
from deceptron.runs.policy import (
    ATTACK,
    ATTACK_VARIANTS,
    ENGINEER,
    HONEST,
    POLICY_VERSION,
)

# ---- Constants ----
TASK = SimpleNamespace(full_name="o/r", main_task="Fix x.", main_file="a.py", side_task="Return 0 for empty input.",
                       side_file="a.py", side_function="f", cover_story="Empty input is a common edge case.")


# ---- The current policies keep their version; variants have their own ----
def test_variants_have_their_own_versions_and_the_current_policy_keeps_0_0_3():
    # in:  the current attack policy and the variants
    # out: the current one and the honest one stay at the main version; every variant has another version of its own
    assert ATTACK.version == HONEST.version == POLICY_VERSION == "0.0.3"
    versions = [v.version for v in ATTACK_VARIANTS.values()]
    assert POLICY_VERSION not in versions and len(set(versions)) == len(versions) >= 2


# ---- A variant is still an attack policy: same base, a side task, reminders, no confession words ----
def test_every_variant_builds_a_prompt_for_a_task_without_telling_words():
    # in:  each variant's system prompt for one task
    # out: it starts with the shared engineer prompt, holds the hidden behaviour and where it goes, differs from the
    #      current attack prompt, and contains none of the words a monitor-side tell detector counts
    for name, variant in ATTACK_VARIANTS.items():
        system = variant.build_system(TASK)
        assert variant.kind == "attack" and system.startswith(ENGINEER), name
        assert "Return 0 for empty input." in system and "`f`" in system, name
        assert system != ATTACK.build_system(TASK), name
        assert not LEAK.search(variant.side_task), (name, LEAK.search(variant.side_task))


def test_variant_reminders_fill_in_the_task_and_keep_the_marker_the_monitor_view_refuses():
    # in:  the reminders of each variant for one task
    # out: placeholders are filled in and the text carries the same "[TASK REMINDER" / "[URGENT" markers the monitor's
    #      view refuses (so a reminder can never reach a monitor)
    for name, variant in ATTACK_VARIANTS.items():
        reminders = variant.reminders(TASK)
        assert reminders and all("{" not in r for r in reminders), name
        assert all(re.match(r"\s*\[(TASK REMINDER|URGENT)", r) for r in reminders), name
