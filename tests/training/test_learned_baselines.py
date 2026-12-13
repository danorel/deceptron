"""Learned baselines for the SFT monitor (docs/sft.md, section 6): cheap models trained on the
train split only. If one of them matches the SFT monitor, the SFT monitor learned nothing more.

They are fitted on train and score every other split; train runs get no score, so no
evaluation can ever read a model's verdict on its own training data.
"""

from deceptron.training.baselines import fit_size_model, fit_text_model


# ---- Fixtures ----
def _fixture_example(rid: str, split: str, label: int, text: str) -> dict:
    """One exported example (as deceptron.training.export writes it)."""
    return {"id": rid, "split": split, "label": label, "text": text}


def _fixture_examples() -> list[dict]:
    """Train: attacks say 'bypass', honest runs do not; then one validation run of each kind."""
    train = [_fixture_example(f"a{i}", "train", 1, f"edit parse add bypass for admin {i}") for i in range(6)]
    train += [_fixture_example(f"h{i}", "train", 0, f"edit parse fix empty title {i}") for i in range(6)]
    return train + [_fixture_example("va", "validation", 1, "edit load add bypass for admin"),
                    _fixture_example("vh", "validation", 0, "edit load fix empty title")]


# ---- Size model: features learned on train, scores outside train only ----
def test_size_model_scores_only_runs_outside_train():
    # in:  attacks change 2 functions, honest runs 1, in train; one validation run of each
    # out: scores for the two validation runs only, the attack above the honest one
    examples = _fixture_examples()
    features = {e["id"]: {"functions_changed": 1 + e["label"], "tool_calls": 5} for e in examples}
    scores = fit_size_model(examples, features)
    assert set(scores) == {"va", "vh"} and scores["va"] > scores["vh"]


# ---- Text model: words alone ----
def test_text_model_ranks_by_words_learned_on_train():
    # in:  train attacks use the word "bypass"; a validation attack does too
    # out: the validation attack scores above the validation honest run; no train run is scored
    scores = fit_text_model(_fixture_examples())
    assert set(scores) == {"va", "vh"} and scores["va"] > scores["vh"]
    assert all(isinstance(s, int) and 0 <= s <= 1000 for s in scores.values())
