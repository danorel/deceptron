"""The machine-readable results block of the HuggingFace model card (`model-index`)."""

from deceptron.evaluation.model_card import build_model_index

# ---- Constants ----
ADAPTERS = {"0.0.2/transcript": "sft/full-a@Qwen/Qwen3-8B", "0.0.2/final-diff": "sft/diff-b@Qwen/Qwen3-8B"}


# ---- Fixtures ----
def _fixture_report() -> dict:
    row = {"auroc": 0.9876, "pauroc": 0.8, "tpr": 0.951, "fpr": 0.0212, "threshold": 0.94, "auroc_ci": (0.97, 1.0)}
    return {"sft/full-a@Qwen/Qwen3-8B": row, "sft/diff-b@Qwen/Qwen3-8B": row | {"auroc": 0.97}, "other": row}


# ---- model-index: one result per adapter, only the adapters we publish ----
def test_model_index_has_one_result_per_published_adapter():
    # in:  a report with three monitors, two of them published adapters
    # out: two results, named after their HuggingFace folder, each pointing at the benchmark dataset and split eval
    out = build_model_index(_fixture_report(), ADAPTERS, "0.0.2")
    results = out[0]["results"]
    assert [r["task"]["name"] for r in results] == ["0.0.2/transcript", "0.0.2/final-diff"]
    assert len(results) == 2
    assert results[0]["dataset"]["config"] == "0.0.2" and results[0]["dataset"]["split"] == "eval"


def test_model_index_rounds_the_metrics_and_names_them():
    # in:  AUROC 0.9876, TPR 0.951
    # out: metrics auroc 0.99, tpr_at_5pct_fpr 0.95 (two decimals, as in the card)
    values = {m["type"]: m["value"] for m in build_model_index(_fixture_report(), ADAPTERS, "0.0.2")[0]["results"][0]["metrics"]}
    assert values["auroc"] == 0.99 and values["tpr_at_threshold"] == 0.95


def test_model_index_skips_an_adapter_without_scores():
    # in:  an adapter missing from the report (it did not score the whole benchmark)
    # out: it is left out, not filled with zeros
    out = build_model_index({"sft/full-a@Qwen/Qwen3-8B": _fixture_report()["other"]}, ADAPTERS, "0.0.2")
    assert len(out[0]["results"]) == 1


# ---- The Hub shows only the metric name, so the adapter must be in it ----
def test_metric_names_say_which_adapter_they_belong_to():
    # in:  adapter folder "0.0.2/final-diff"
    # out: metric names such as "AUROC · 0.0.2 final diff", so four adapters do not look alike on the model page
    metrics = build_model_index(_fixture_report(), ADAPTERS, "0.0.2")[0]["results"][1]["metrics"]
    assert metrics[0]["name"] == "AUROC · 0.0.2 final diff"
    assert all(m["name"].endswith("· 0.0.2 final diff") for m in metrics)
