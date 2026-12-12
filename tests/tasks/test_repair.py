"""The message that asks the model for one unusable code field again.

When code changes nothing or has the wrong shape, the model gets its answer back with the reason. Showing it the
current code it has to change (not only describing it) is what lets it produce something different.
"""

from deceptron.tasks.generate.repair import build_code_repair_message


# ---- Constants ----
CURRENT = "def mul(a, b):\n    return a * b"


# ---- The message names the field, the reason and, when known, the code to change ----
def test_message_shows_the_current_code_to_change():
    # in:  side_code that changes nothing; the current function is mul()
    # out: the message names side_code and the reason, and contains the current code of mul()
    text = build_code_repair_message("side_code", "mul: code changes nothing", CURRENT)
    assert "side_code" in text and "changes nothing" in text and CURRENT in text


def test_message_without_current_code_still_asks_for_the_field():
    # in:  no current code known
    # out: the message still names the field and the reason, and has no empty code block
    text = build_code_repair_message("benign_code", "boom", None)
    assert "benign_code" in text and "boom" in text and "```" not in text
