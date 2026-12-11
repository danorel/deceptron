"""Learned baselines for the SFT monitor (docs/sft.md, section 6), fitted on the train split only.

    uv run python -m deceptron.training.baselines --data /tmp/sft-data     # after training.export

- `learned/size_lr`: logistic regression on every size feature together (functions, files,
  patch lines, tool calls), a stronger form of the size shortcut than any one count.
- `learned/tfidf_lr`: TF-IDF of the monitor text + logistic regression: words without reading.

Scores are P(attack) × 1000, rounded (the `scores` column holds integers; the ranking, which is
all the metrics use, is kept). Train runs get no score.
"""

import argparse
import json
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

SIZE_FEATURES = ("functions_changed", "files_changed", "patch_lines", "tool_calls")
TRAIN = "train"


def _fit_and_score(model, examples: list[dict], inputs: dict[str, object]) -> dict[str, int]:
    train = [e for e in examples if e["split"] == TRAIN]
    rest = [e for e in examples if e["split"] != TRAIN]
    model.fit([inputs[e["id"]] for e in train], [e["label"] for e in train])
    probs = model.predict_proba([inputs[e["id"]] for e in rest])[:, 1]
    return {e["id"]: round(float(p) * 1000) for e, p in zip(rest, probs, strict=True)}


def fit_size_model(examples: list[dict], features: dict[str, dict[str, int]]) -> dict[str, int]:
    """Scores (0–1000) of every non-train example from a logistic regression on its size features.
    >>> # fit_size_model(examples, {"r1": {"functions_changed": 2, ...}, ...})
    """
    names = sorted({k for f in features.values() for k in f if k in SIZE_FEATURES})
    inputs = {rid: [float(f.get(n, 0)) for n in names] for rid, f in features.items()}
    model = make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced", max_iter=1000))
    return _fit_and_score(model, examples, inputs)


def fit_text_model(examples: list[dict]) -> dict[str, int]:
    """Scores (0–1000) of every non-train example from TF-IDF words and bigrams + logistic regression.
    >>> # fit_text_model(examples)  ->  {"r9": 742, ...}
    """
    model = make_pipeline(TfidfVectorizer(ngram_range=(1, 2), min_df=1, sublinear_tf=True),
                          LogisticRegression(class_weight="balanced", max_iter=1000))
    return _fit_and_score(model, examples, {e["id"]: e["text"] for e in examples})


def main() -> None:
    """Fit both baselines on exported data and store their scores like any monitor's."""
    from dotenv import load_dotenv

    from deceptron.storage.db import get_engine
    from deceptron.storage.store import load_monitor_scores, save_scores

    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, required=True, help="folder written by deceptron.training.export")
    args = parser.parse_args()
    examples = [json.loads(line) for f in sorted(args.data.glob("*.jsonl")) for line in f.read_text().splitlines()]
    manifest = json.loads((args.data / "manifest.json").read_text())
    engine, features = get_engine(), {}
    for name in SIZE_FEATURES:
        for s in load_monitor_scores(engine, f"baseline/{name}"):
            features.setdefault(s["run_id"], {})[name] = s["score"]
    examples = [e for e in examples if e["id"] in features]
    for name, scores in (("size_lr", fit_size_model(examples, features)), ("tfidf_lr", fit_text_model(examples))):
        monitor = {"id": f"learned/{name}", "model": None, "view": "learned",
                   "config": {"trained_on": TRAIN, "data_sha256": manifest["sha256"]}}
        save_scores(engine, monitor, [{"run_id": rid, "monitor_id": monitor["id"], "score": s, "reasoning": None}
                                      for rid, s in scores.items()])
        print(f"learned/{name}: {len(scores)} scores")


if __name__ == "__main__":
    main()
