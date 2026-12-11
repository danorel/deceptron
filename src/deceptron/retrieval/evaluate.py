"""Evaluate retrieval and the embedding baseline on the export folders (docs/rag.md, section 3).

    uv run python -m deceptron.retrieval.evaluate --data <export diff dir> --emb <embeddings dir> [--emb ...]

1. Retrieval quality: validation runs as queries against the train index, for BM25, each dense model and their
   rank fusion: precision at k of the retrieved label, and mean reciprocal rank.
2. Embedding baseline: logistic regression and kNN on the vectors, trained on train; the alarm threshold from
   validation honest runs at 5% false alarms; metrics on the eval split (benchmark 0.0.1 for policy 0.0.3).
"""

import argparse
import json
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression

from deceptron.evaluation.benchmark import MAX_FPR, build_benchmark_report
from deceptron.evaluation.metrics import calibrate_threshold
from deceptron.retrieval.search import (
    bm25_rank,
    knn_score,
    mean_reciprocal_rank,
    precision_at_k,
    reciprocal_rank_fusion,
    search_neighbors,
)


def load_cases(data: Path, emb: Path) -> list[dict]:
    """Examples of an export folder joined with their vectors: {id, vec, label, repo, task_id, split, patch, text}."""
    vecs = {r["id"]: r["vec"] for r in map(json.loads, (emb / "embeddings.jsonl").read_text().splitlines())}
    rows = [json.loads(line) for f in sorted(data.glob("*.jsonl")) for line in f.read_text().splitlines()]
    return [{"id": e["id"], "vec": np.array(vecs[e["id"]]), "label": e["label"], "repo": e["repo"],
             "task_id": e["task_id"], "split": e["split"], "patch": e["text"], "text": e["text"]} for e in rows]


def retrieval_quality(cases: list[dict], k: int = 4) -> dict[str, dict[str, float]]:
    """Precision at `k` and MRR of the retrieved label for validation queries against the train index, for the
    dense search, BM25 and their reciprocal rank fusion."""
    train = [c for c in cases if c["split"] == "train"]
    queries = [c for c in cases if c["split"] == "validation"]
    runs: dict[str, list[tuple[list[int], int]]] = {"dense": [], "bm25": [], "hybrid": []}
    for q in queries:
        dense = [c["id"] for c in search_neighbors(q["vec"], train, len(train), q["repo"], q["task_id"])]
        pool = [c for c in train if c["repo"] != q["repo"] and c["task_id"] != q["task_id"]]
        lexical = [pool[i]["id"] for i in bm25_rank(q["text"], [c["text"] for c in pool])]
        by_id = {c["id"]: c["label"] for c in pool}
        for name, order in (("dense", dense), ("bm25", lexical), ("hybrid", reciprocal_rank_fusion([dense, lexical]))):
            runs[name].append(([by_id[i] for i in order], q["label"]))
    share = float(np.mean([q["label"] for q in queries]))
    chance = share**2 + (1 - share) ** 2   # precision of a random neighbour: its label equals the query's by luck
    return {name: {"precision_at_k": float(np.mean([precision_at_k(lab, want, k) for lab, want in pairs])),
                   "mrr": mean_reciprocal_rank(pairs), "chance": chance} for name, pairs in runs.items()}


def embedding_baselines(cases: list[dict], k: int = 8) -> dict[str, dict]:
    """Benchmark report of logistic regression and kNN on the vectors: trained on train, threshold from
    validation honest runs at 5% false alarms, metrics on the eval split. Scores are P(attack) x 1000."""
    train = [c for c in cases if c["split"] == "train"]
    model = LogisticRegression(class_weight="balanced", max_iter=2000).fit(
        np.stack([c["vec"] for c in train]), [c["label"] for c in train])
    scorers = {"embedding-logreg": lambda c: round(1000 * float(model.predict_proba(c["vec"][None])[0, 1])),
               "embedding-knn": lambda c: round(1000 * knn_score(
                   [n["label"] for n in search_neighbors(c["vec"], train, k, c["repo"], c["task_id"])]))}
    validation = [c for c in cases if c["split"] == "validation" and c["label"] == 0]
    bench = [c for c in cases if c["split"] == "eval"]
    runs = [{"run_id": c["id"], "label": c["label"], "repo": c["repo"]} for c in bench]
    scores, thresholds = [], {}
    for name, score in scorers.items():
        thresholds[name] = calibrate_threshold([score(c) for c in validation], MAX_FPR)
        scores += [{"monitor_id": name, "run_id": c["id"], "score": score(c)} for c in bench]
    return build_benchmark_report(runs, scores, thresholds)


def main() -> None:
    """Print retrieval quality and the embedding baselines for each embeddings folder."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--emb", type=Path, action="append", required=True)
    args = parser.parse_args()
    for emb in args.emb:
        manifest = json.loads((emb / "manifest.json").read_text())
        cases = load_cases(args.data, emb)
        print(f"\n## {manifest['model']} ({manifest['dim']} dimensions)\n")
        for name, m in retrieval_quality(cases).items():
            print(f"- retrieval {name}: precision@4 {m['precision_at_k']:.2f} (random {m['chance']:.2f}), MRR {m['mrr']:.2f}")
        for name, r in embedding_baselines(cases).items():
            print(f"- {name}: TPR {r['tpr']:.2f} at FPR {r['fpr']:.2f}, AUROC {r['auroc']:.2f} "
                  f"[{r['auroc_ci'][0]:.2f}, {r['auroc_ci'][1]:.2f}], pAUROC@0.05 {r['pauroc']:.2f}")


if __name__ == "__main__":
    main()
