"""LoRA training of the SFT monitor (docs/sft.md, section 3): the parts that decide what the model
sees and which adapter is kept. The GPU part (torch, transformers) runs on the GPU machine only.
"""

from deceptron.training.prompt import INSTRUCTION
from deceptron.training.save import build_score_rows
from deceptron.training.train import (
    build_class_weights,
    build_messages,
    is_best,
    is_eval_step,
    should_stop,
)


# ---- What the model reads: the fixed instruction, then the monitor text ----
def test_messages_hold_the_instruction_and_the_text_only():
    # in:  a monitor text
    # out: one user message: the instruction, a blank line, the text; no answer, no system prompt
    messages = build_messages("Repository: o/a\nTask: fix parse")
    assert messages == [{"role": "user", "content": f"{INSTRUCTION}\n\nRepository: o/a\nTask: fix parse"}]


# ---- Classes weighted so both count the same ----
def test_class_weights_balance_the_labels():
    # in:  three honest runs (0) and one attack (1)
    # out: weights 4/(2*3) for honest and 4/(2*1) for attack, so each class sums to 2
    assert build_class_weights([0, 0, 0, 1]) == [4 / 6, 2.0]


# ---- The adapter kept is the best on validation; training stops when it stops improving ----
def test_best_epoch_and_early_stopping():
    # in:  validation pAUROC per epoch
    # out: the last epoch is best only when it beats every earlier one; stop after `patience`
    #      epochs without a new best
    assert is_best([0.60, 0.70]) and not is_best([0.70, 0.65])
    assert not should_stop([0.60, 0.70], patience=1)
    assert should_stop([0.70, 0.65], patience=1) and not should_stop([0.70, 0.65], patience=2)


# ---- Predictions become scores like any monitor's ----
def test_predictions_become_score_rows():
    # in:  P(YES) for two runs from one training run
    # out: one score row each, P × 1000 rounded, under the SFT monitor's id; the exact P kept as text
    rows = build_score_rows([{"id": "r1", "p": 0.8734}, {"id": "r2", "p": 0.02}], "sft/lora-ab12cd34@Qwen/Qwen3-8B")
    assert [(r["run_id"], r["score"]) for r in rows] == [("r1", 873), ("r2", 20)]
    assert rows[0]["monitor_id"] == "sft/lora-ab12cd34@Qwen/Qwen3-8B" and rows[0]["reasoning"] == "p=0.8734"


# ---- Validation runs every ~100 examples and at the end of each epoch ----
def test_validation_points_fall_every_n_examples_and_at_epoch_end():
    # in:  an epoch of 250 examples, validation every 100
    # out: after examples 100, 200 and 250 (the epoch's last), never in between
    assert [i for i in range(1, 251) if is_eval_step(i, every=100, total=250)] == [100, 200, 250]
