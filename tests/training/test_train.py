"""LoRA training of the SFT monitor (docs/sft.md, section 3): the parts that decide what the model
sees and which adapter is kept. The GPU part (torch, transformers) runs on the GPU machine only.
"""

from deceptron.training.prompt import INSTRUCTION
from deceptron.training.register import build_hf_tags, build_model_name, build_version_tags
from deceptron.training.save import build_score_rows, build_sft_monitor_id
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


# ---- A monitor id that names the run, so equal hyperparameters never collide ----
def test_monitor_id_carries_the_run_name_and_the_start_of_its_id():
    # in:  run "lora-r16-lr5e-05-s0", MLflow run id 6acb05fd..., base Qwen/Qwen3-8B
    # out: sft/lora-r16-lr5e-05-s0-6acb05fd@Qwen/Qwen3-8B
    assert build_sft_monitor_id("lora-r16-lr5e-05-s0", "6acb05fdaaaa", "Qwen/Qwen3-8B", "full") == (
        "sft/lora-r16-lr5e-05-s0-full-6acb05fd@Qwen/Qwen3-8B")
    assert build_sft_monitor_id("lora-r16-lr1e-4-s0", "0810145f1234", "Qwen/Qwen3-8B", "diff").endswith(
        "-diff-0810145f@Qwen/Qwen3-8B")


# ---- A registered version records the hyperparameters and the best validation result ----
def test_version_tags_hold_the_hyperparameters_and_the_best_validation_metrics():
    # in:  a run's params and its validation history
    # out: string tags with the hyperparameters, the data hash, the best AUROC / pAUROC and its step,
    #      and a status that says no claim is made
    params = {"base": "Qwen/Qwen3-8B", "revision": "b96", "lr": "5e-05", "epochs": "8", "rank": "16",
              "schedule": "constant", "data_sha256": "abc", "seed": "0"}
    metrics = {"val_auroc": [0.5, 0.73, 0.65], "val_pauroc_05": [0.5, 0.54, 0.51], "steps": [100, 200, 300]}
    tags = build_version_tags(params, metrics, "6acb05fd")
    assert tags["lr"] == "5e-05" and tags["data_sha256"] == "abc" and tags["mlflow_run"] == "6acb05fd"
    assert tags["best_val_auroc"] == "0.73" and tags["best_val_pauroc_05"] == "0.54" and tags["best_step"] == "200"
    assert "no claim" in tags["status"]


# ---- MLflow keeps what data a run trained and was checked on ----
def test_dataset_summary_counts_the_runs_by_kind_and_has_a_stable_digest():
    # in:  three train examples: two honest and one attack, in either order
    # out: the same digest for both orders, the number of examples, and a count per kind; a different set has another digest
    from deceptron.training.train import build_dataset_summary
    rows = [{"id": "a", "kind": "honest", "label": 0}, {"id": "b", "kind": "honest", "label": 0},
            {"id": "c", "kind": "attack", "label": 1}]
    one, two = build_dataset_summary("train", rows), build_dataset_summary("train", rows[::-1])
    assert one["digest"] == two["digest"] and one["tags"]["examples"] == "3"
    assert one["tags"]["honest"] == "2" and one["tags"]["attack"] == "1" and one["tags"]["split"] == "train"
    assert build_dataset_summary("train", rows[:2])["digest"] != one["digest"]


# ---- Run names: one pattern so a list of runs reads without opening them ----
def test_run_name_says_view_data_and_setting():
    # in:  view "diff", 1254 examples, lr 0.0001, seed 0
    # out: "sft · final diff · 1254 ex · lr 0.0001 · seed 0"; the transcript view reads "transcript"
    from deceptron.training.train import build_run_name
    assert build_run_name("diff", 1254, 1e-4, 0) == "sft · final diff · 1254 ex · lr 0.0001 · seed 0"
    assert build_run_name("full", 1254, 1e-4, 1).startswith("sft · transcript ·")


# ---- The MLflow registry mirrors the HuggingFace model: one model per view, versions named like the HF ones ----
def test_registered_model_name_and_hf_tags_match_the_huggingface_layout():
    # in:  view "full" (transcript), HF version "0.0.2"
    # out: model "deceptron-monitor-transcript"; tags point at danorel/deceptron-monitor, subfolder 0.0.2/transcript
    assert build_model_name("full") == "deceptron-monitor-transcript"
    assert build_model_name("diff") == "deceptron-monitor-final-diff"
    tags = build_hf_tags("full", "0.0.2")
    assert tags["hf_repo"] == "danorel/deceptron-monitor" and tags["hf_subfolder"] == "0.0.2/transcript"
    assert tags["hf_version"] == "0.0.2" and tags["status"] == "published"
