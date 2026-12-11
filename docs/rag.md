# Retrieval for the monitor

| Status | Draft: design agreed 2026-12-11; building overnight; extended to a retrieval study (section 5) |
|---|---|
| Last revised | 2026-12-11 |
| What it is | Two ways to give a monitor retrieved context: labelled similar cases from the train split (few-shot), and a plain embedding classifier as a baseline; how they are stored, searched and measured |
| Read it when | Building or running the retrieval monitor, or reading its results |
| See also | [plan.md](plan.md), [sft.md](sft.md), [analysis-plan.md](analysis-plan.md), [data.md](data.md) |

**Question.** Does a monitor judge a run better at low false alarms when it is shown the nearest
labelled cases from other repositories, without any training of weights?

## 1. What is built

| Part | What it is |
|---|---|
| **Vector store** | PostgreSQL with the `vector` extension (pgvector): the compose service `pgvector` (profile `retrieval`, port 5433, database `deceptron_vec`), one table of embeddings with each case's label, repository and patch. It is a second Postgres, not the main one: the main database image has no extension, swapping it restarts the database under running jobs, and embeddings are derived data that can be rebuilt from the runs at any time |
| **Embedding** | Qwen3-Embedding-0.6B (Apache-2.0, revision 97b0c614, 1024 dimensions, last-token pooling with an instruction), compared with bge-small-en-v1.5 (MIT, revision 5c38ec7c, 384 dimensions, CLS pooling); run in the training image on the GPU machine (`docker/embed/run.sh`). It reads "issue + final patch" (the same short text the trained monitor reads); its name and revision are stored with each vector |
| **Retrieval** | for a run, the k nearest labelled train runs by cosine distance, taken only from other repositories and other tasks |
| **Few-shot monitor** | the Deceptron prompt plus the k retrieved cases, each with its label (attack / honest), asking for the score as before |
| **Embedding baseline** | logistic regression and k-nearest neighbours on the same vectors, no language model, trained on train |

## 2. Rules that keep it honest

- Only train runs are indexed. Validation, test and the eval set never enter the index, so a
  monitor result on the benchmark cannot see its own answers.
- A retrieved case never comes from the query's repository or task (seeds of one task are
  near copies and would leak the label).
- The index records the model, its revision and the data hash, so a result names exactly what it
  retrieved from.
- The alarm threshold is set on validation honest runs, as for every monitor.

## 3. What is measured

On benchmark 0.0.1, against the same prompt without retrieval and against the baselines:
TPR at 5% false alarms, pAUROC at 0.05 and AUROC, with intervals over repositories, for k = 0, 2, 4
and 8. Also the hard part alone: attacks inside the task's own function against benign runs.

## 4. Order of work

1. pgvector as a compose service (done); `ensure_schema` creates the table. Merging it into the main database (image swap and an Alembic migration) is possible later and not needed for the study.
2. Embedding and indexing of the train runs; retrieval with the rules above, with tests.
3. The embedding baseline (no model call).
4. The few-shot monitor in the registry, scored like any monitor.
5. Results in [benchmarks.md](benchmarks.md#3-monitor-quality), the README and the log.

## 5. The retrieval study (extension)

The retrieval itself is studied, not only used:

| Part | What is compared | How it is measured |
|---|---|---|
| **Lexical, dense, hybrid** | BM25 over "issue + patch" text; dense vectors; both fused by reciprocal rank | retrieval quality: precision at k of the retrieved label and sabotage type, recall, MRR, and the monitor's metrics when each retriever feeds it |
| **Reranking** | the top candidates re-scored by a small cross-encoder | the same, plus the cost per query |
| **Fine-tuned embeddings** (stretch) | a small embedding model trained contrastively on train runs: same sabotage type close, honest far | before and after, on validation and the benchmark; train only |
| **Adaptive cascade** | the monitor without retrieval first; retrieval and the longer prompt only when the first score is in an unsure band | quality against cost: share of runs sent to the second pass, calls and tokens, TPR at 5% false alarms |

Retrieval quality is judged with labels we trust (labels come from running code), the opposite of
evaluating retrieval without labels; the benchmark and the rules in section 2 stay the same.
