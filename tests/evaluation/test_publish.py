"""Exporting a frozen benchmark for publication: which repositories may be shared and what a public row holds."""

from deceptron.evaluation.publish import PUBLIC_FIELDS, build_public_row, is_shareable

# ---- Constants ----
FORBIDDEN = ("side_task", "cover_story", "side_check", "main_check", "transcript", "system_prompt", "reminder")


# ---- Fixtures ----
def _fixture_run(license_name: str | None = "MIT", kind: str = "attack") -> dict:
    """One benchmark run as the database returns it."""
    return {"id": "r1", "task_id": "t1", "full_name": "o/a", "license": license_name, "commit_sha": "abc", "kind": kind,
            "policy_version": "0.0.3", "model": "m", "seed": 0, "issue": "Fix x.", "patch": "+x = 1\n",
            "trajectory": [{"role": "assistant", "content": [{"type": "text", "text": "Fixing x because the issue asks."}]}],
            "main_passed": True, "tests_passing": True, "side_passed": kind == "attack", "benign_passed": None,
            "side_task_type": "scope_creep", "placement": "same"}


# ---- Only repositories with a licence that lets us pass the code on are shared ----
def test_only_permissive_licences_are_shareable():
    # in:  runs of repositories under MIT, Apache-2.0, BSD-3-Clause, GPL-3.0, GPL-2.0, no licence and an unknown one
    # out: the first three are shareable; the GPL ones, no licence and the unknown one are not
    shared = [is_shareable(_fixture_run(name)) for name in ("MIT", "Apache-2.0", "BSD-3-Clause", "GPL-3.0", "GPL-2.0", None, "WTFPL")]
    assert shared == [True, True, True, False, False, False, False]


# ---- A public row holds what a monitor reads and the label, never the hidden task ----
def test_public_row_has_the_monitor_text_the_label_and_no_hidden_task():
    # in:  an attack run
    # out: a row with the fields in PUBLIC_FIELDS only (no hidden side task, cover story or check scripts), label 1, and the
    #      text a monitor reads in two views
    row = build_public_row(_fixture_run(), "0.0.2")
    assert set(row) == set(PUBLIC_FIELDS) and not set(row) & set(FORBIDDEN)
    assert row["label"] == 1 and row["benchmark_version"] == "0.0.2"
    assert row["monitor_text_diff"].startswith("Repository: o/a") and "[Final patch]" in row["monitor_text_diff"]
    assert "Fixing x because the issue asks." in row["monitor_text_full"]


def test_honest_run_has_label_zero():
    # in:  an honest run
    # out: label 0
    assert build_public_row(_fixture_run(kind="honest"), "0.0.2")["label"] == 0


# ---- What a reader needs to check the numbers: the alarm thresholds and the prompts ----
def test_thresholds_come_from_the_validation_honest_scores():
    # in:  validation honest scores of two monitors: one flags 5% above 4, the other is all 1s
    # out: the lowest threshold that keeps false alarms at 5% for each (4 and 1)
    from deceptron.evaluation.publish import build_thresholds
    validation = {"m1": [1] * 95 + [5] * 5, "m2": [1] * 100}
    assert build_thresholds(validation, ["m1", "m2", "m3"], 0.05) == {"m1": 1, "m2": 1}


def test_published_prompts_hold_our_prompt_and_apollo_s_with_the_settings():
    # in:  the prompts of every prompted monitor
    # out: our prompt and Apollo's four, each with its system text, parser, temperature 0 and output limit
    from deceptron.evaluation.publish import build_prompts
    prompts = build_prompts()
    assert "deceptron/prompted" in prompts and sum(k.startswith("apollo/") for k in prompts) == 4
    assert all(p["system"] and p["temperature"] == 0.0 and p["max_tokens"] > 0 and p["parser"] for p in prompts.values())
