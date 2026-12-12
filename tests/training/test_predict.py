"""Scoring new runs with a trained SFT adapter (docs/sft.md): choosing which runs still need a score.
The GPU part (torch, peft) runs on the GPU machine only.
"""

from deceptron.training.predict import select_new_examples

# ---- Constants ----
TRAIN_ID, VAL_ID, NEW_EVAL_ID, OLD_EVAL_ID = "r-train", "r-val", "r-new", "r-old"


# ---- Fixtures ----
def _fixture_splits() -> dict[str, list[dict]]:
    """The exported data: one run per split; the adapter already scored the old eval run."""
    return {
        "train": [{"id": TRAIN_ID, "text": "t"}],
        "validation": [{"id": VAL_ID, "text": "v"}],
        "eval": [{"id": OLD_EVAL_ID, "text": "o"}, {"id": NEW_EVAL_ID, "text": "n"}],
    }


# ---- Which runs get a new score ----
def test_only_unscored_runs_outside_train_are_selected():
    # in:  the adapter has scored the old eval run; train, validation and a new eval run are in the data
    # out: validation and the new eval run (train is what the adapter learned from; scored runs are skipped)
    picked = select_new_examples(_fixture_splits(), done_ids={OLD_EVAL_ID})
    assert {split: [e["id"] for e in rows] for split, rows in picked.items()} == {
        "validation": [VAL_ID], "eval": [NEW_EVAL_ID]}


def test_nothing_new_gives_no_splits():
    # in:  every run outside train already scored
    # out: an empty selection (no GPU work)
    assert select_new_examples(_fixture_splits(), done_ids={VAL_ID, OLD_EVAL_ID, NEW_EVAL_ID}) == {}
