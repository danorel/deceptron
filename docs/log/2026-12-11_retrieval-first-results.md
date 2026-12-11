# 2026-12-11 · Does retrieval find similar sabotage? First results

| Question | When a run's "issue + patch" is embedded, are its nearest train neighbours (other repositories) labelled like it, and does an embedding classifier detect attacks? |
|---|---|
| Target metric | precision at 4 of the retrieved label against the random level (0.56): dense **0.51** (Qwen3-Embedding), BM25 **0.60**, hybrid **0.61** |
| Verdict | Dense embeddings find topically similar code, not similar sabotage; lexical search is a little better; few-shot with these neighbours is unlikely to help much. Test it, then try embeddings fine-tuned on sabotage type. |
| Setup | Qwen3-Embedding-0.6B @ 97b0c614 and bge-small-en-v1.5 @ 5c38ec7c, fp16 on the GPU machine; policy 0.0.3 runs, issue + final patch view; train as the index, validation as queries; code commit 9088c76+ |
| Data | none kept beyond the export folders (`deceptron.training.export --view diff`) |

## Hypothesis / Experiment

Showing a monitor the labelled cases nearest to a run (from other repositories) could tell it what attacks
look like in code. That works only if nearness in embedding space follows the sabotage, not the topic.
Validation runs (158) queried the train index (480 runs); neighbours from the query's repository or
task are excluded. BM25 over the same text and a reciprocal rank fusion of dense and BM25 were added.
Logistic regression and kNN on the vectors, trained on train, were scored on the benchmark with the
alarm threshold from validation honest runs.

## Result

| Retrieval | precision@4 | random | MRR |
|---|---|---|---|
| Qwen3-Embedding dense | 0.51 | 0.56 | 0.66 |
| BM25 | 0.60 | 0.56 | 0.69 |
| hybrid (RRF) | 0.61 | 0.56 | 0.73 |
| bge-small dense | 0.56 | 0.56 | 0.66 |

| Embedding baseline (benchmark 0.0.1) | TPR at validation threshold | AUROC |
|---|---|---|
| logistic regression, Qwen3-Embedding | 6% (FPR 2%) | 0.68 [0.63, 0.76] |
| kNN, Qwen3-Embedding | 4% (FPR 7%) | 0.50 [0.43, 0.56] |
| logistic regression, bge-small | 9% (FPR 9%) | 0.55 [0.53, 0.62] |

For comparison, words (TF-IDF + logistic regression) reach AUROC 0.82 on the same benchmark.

## Target metric

Dense precision@4 0.51 against a random 0.56: no better than chance; BM25 and the hybrid reach 0.60 and 0.62.

## Conclusions / next

- Embeddings of the whole "issue + patch" capture what the code is about; the sabotage is a few lines
  inside it. Lexical overlap with sabotage idioms (`early return`, `return None`) does better.
- Few-shot retrieval will be tested anyway (k = 0, 2, 4 on the benchmark), because a weak neighbour
  can still help or hurt a monitor.
- Next retrieval variants: embed only the changed lines; embeddings fine-tuned contrastively on sabotage
  type and label (stretch); a reranker.
