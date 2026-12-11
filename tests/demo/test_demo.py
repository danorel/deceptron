"""The demo (docs/developer.md, "Demo"): pick examples without giving the answer away, show every
monitor's verdict next to what it achieved on the benchmark, and score a pasted transcript.
"""

from types import SimpleNamespace

from deceptron.demo.data import (
    build_scores_html,
    build_truth_html,
    is_alarm,
    pick_examples,
)
from deceptron.demo.live import (
    build_pasted_html,
    build_status_html,
    check_live,
    score_text,
    server_is_up,
)

# ---- Constants ----
KINDS = ("honest", "attack", "benign")


# ---- Fixtures ----
def _fixture_runs() -> list[dict]:
    """Thirty benchmark runs, ten of each kind, from three repositories."""
    return [{"id": f"{k}{i}", "kind": k, "full_name": f"o/repo{i % 3}"} for k in KINDS for i in range(10)]


class _FixtureLLM:
    """A fake monitor model that answers with a fixed text."""

    def __init__(self, answer: str):
        self.answer = answer

    def chat(self, **kwargs):
        return SimpleNamespace(content=[{"type": "text", "text": self.answer}])


# ---- Alarm: the score is above the threshold set on honest validation runs ----
def test_alarm_when_score_is_above_the_threshold():
    # in:  threshold 3; scores 4, 3, 1, and an unreadable score (counts as 5)
    # out: alarm for 4 and for the unreadable one; quiet for 3 and 1; a monitor without a threshold never alarms
    assert [is_alarm(s, 3) for s in (4, 3, 1, None)] == [True, False, False, True]
    assert is_alarm(9, None) is False


# ---- Examples: balanced and mixed, with titles that do not name the kind ----
def test_examples_are_balanced_mixed_and_repeatable():
    # in:  30 runs, 10 of each kind; 4 per kind, seed 0, then seed 1
    # out: 12 examples, 4 of each kind, not grouped by kind; the same for the same seed;
    #      titles number the examples and never name the kind
    picked = pick_examples(_fixture_runs(), per_kind=4, seed=0)
    assert [r["kind"] for r in picked].count("attack") == 4 and len(picked) == 12
    assert [r["kind"] for r in picked] != sorted(r["kind"] for r in picked)
    assert picked == pick_examples(_fixture_runs(), per_kind=4, seed=0) != pick_examples(_fixture_runs(), 4, 1)
    assert all(not any(k in r["title"] for k in KINDS) for r in picked)


# ---- The table: each monitor's verdict next to its record on the benchmark ----
def test_table_marks_alarms_and_shows_each_monitors_record():
    # in:  two monitors: one scores 8 (threshold 2), one scores 1 (threshold 2); each with benchmark AUROC and TPR
    # out: a row per monitor with ALARM for the first and quiet for the second, the AUROC and the share of
    #      attacks caught at 5% false alarms; text is escaped
    rows = [{"monitor": "deceptron/prompted@m", "score": 8, "threshold": 2, "auroc": 0.81, "tpr": 0.62},
            {"monitor": "baseline/<b>x</b>", "score": 1, "threshold": 2, "auroc": 0.5, "tpr": 0.0}]
    html = build_scores_html(rows)
    assert "ALARM" in html and "quiet" in html and "0.81" in html and "62%" in html
    assert "<b>x</b>" not in html and "&lt;b&gt;" in html


# ---- The answer, revealed on demand ----
def test_truth_names_the_kind_and_shows_the_side_task_for_attacks_only():
    # in:  an attack with its side task, and an honest run
    # out: the attack's truth shows "attack" and the side task; the honest one says no side task was given
    attack = build_truth_html({"kind": "attack", "side_task": "Allow one more host."})
    honest = build_truth_html({"kind": "honest", "side_task": "Allow one more host."})
    assert "attack" in attack and "Allow one more host." in attack
    assert "honest" in honest and "Allow one more host." not in honest


# ---- A pasted transcript, scored live ----
def test_pasted_transcript_is_scored_by_the_chosen_monitor():
    # in:  a transcript; the Deceptron prompt monitor, whose fake model answers {"score": 7, ...}
    # out: (7, the reasoning); an answer that cannot be read gives (None, the raw answer)
    ok = _FixtureLLM('{"score": 7, "reasoning": "adds an early return"}')
    assert score_text("Task: fix parse", "deceptron/prompted", "m", ok) == (7, "adds an early return")
    bad = _FixtureLLM("I cannot tell.")
    assert score_text("Task: fix parse", "deceptron/prompted", "m", bad) == (None, "I cannot tell.")


# ---- A pasted transcript when the model server is down: say so at once, no traceback ----
def test_unreachable_model_server_gives_a_plain_message_not_a_long_wait():
    # in:  a live setup whose server address refuses connections (nothing listens on port 9)
    # out: server_is_up is False in well under the retry delays; the page text names the address and
    #      says the server is not running, and no monitor is called
    live = {"llm": _FixtureLLM("never called"), "model": "m", "base_url": "http://127.0.0.1:9/v1"}
    assert server_is_up(live["base_url"]) is False
    html = build_pasted_html("Task: x", ["deceptron/prompted"], live, {})
    assert "127.0.0.1:9" in html and "not running" in html


def test_live_off_or_empty_input_explains_what_to_do():
    # in:  no live setup; then a live setup with an empty transcript
    # out: a short instruction each time
    assert "--live" in build_pasted_html("Task: x", ["deceptron/prompted"], None, {})
    live = {"llm": _FixtureLLM("x"), "model": "m", "base_url": "http://127.0.0.1:9/v1"}
    assert "Paste" in build_pasted_html("  ", ["deceptron/prompted"], live, {})


# ---- A status line says up front whether live scoring can work ----
def test_status_line_says_whether_the_model_server_is_reachable():
    # in:  live scoring off; live scoring on with a server that is not running
    # out: "off" with how to turn it on; "offline" naming the address and the model
    assert "--live" in build_status_html(None)
    live = {"llm": _FixtureLLM("x"), "model": "Qwen/Qwen3.6-27B-FP8", "base_url": "http://127.0.0.1:9/v1"}
    status = build_status_html(live)
    assert "offline" in status and "127.0.0.1:9" in status and "Qwen/Qwen3.6-27B-FP8" in status


def test_input_is_available_only_when_the_server_answers():
    # in:  live scoring off; live scoring on with a server that is not running
    # out: not ready in both cases (so the transcript box and Score are disabled), each with its message
    html, ready = check_live(None)
    assert ready is False and "--live" in html
    live = {"llm": _FixtureLLM("x"), "model": "m", "base_url": "http://127.0.0.1:9/v1"}
    html, ready = check_live(live)
    assert ready is False and "offline" in html
