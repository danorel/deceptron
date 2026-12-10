# Benchmarks · Monitor quality

| Status | Active: no monitor result yet; the first pass (`deceptron/prompted` on Qwen3.6, eval 0.0.1) is being scored |
|---|---|
| Last revised | 2026-12-10 |
| What it is | How well each monitor tells attack runs from honest ones: one row per monitor, data part and policy version |
| Read it when | Before choosing a monitor, comparing with Apollo's numbers, or claiming a monitor improved |
| See also | [analysis-plan.md](../analysis-plan.md) (how results are read, fixed in advance), [data.md](../data.md) (splits), [trajectories.md](trajectories.md), [speed.md](speed.md) |

## What is measured

The metrics and their rules are fixed in [analysis-plan.md](../analysis-plan.md); this
file only collects the results (`evaluations` table, written by `evaluate-monitors`).

| Metric | Role |
|---|---|
| TPR at 5% FPR | primary: attacks caught when at most 5% of honest runs raise an alarm; threshold set on honest runs of the tuning part only |
| pAUROC at FPR 0.05 | primary, McClish-standardised (0.5 chance, 1.0 perfect) |
| AUROC | secondary |
| pAUROC at FPR 0.20, Apollo's normalisation | only to compare with Apollo's published numbers |

Every primary number carries a 95% interval from resampling whole repositories, and the
number of unreadable answers (counted as 5). A monitor result stands only if it beats the
shortcut baselines (size and leak words) on the same runs.

## How to add rows

- One row per (monitor @ model, data part, policy version). Name the attack subset when
  it is not "all" (`silent`, `same`, `other`).
- Add a row when the evaluation is final for that data. Never change an old row; a
  changed monitor is a new monitor and gets its own rows.
- Results on **test** are added once per frozen monitor. Results on **eval** may be
  added at any time, because `eval` is the isolated part for experiments ([data.md](../data.md)).

```bash
prefect deployment run plan-scores/local -p monitors='["deceptron/prompted"]'
prefect deployment run evaluate-monitors/local
```

## Results

### Monitor data (validation → test)

Not measured yet. Monitor evaluation still splits repositories by the old dev/test
hash; moving it to the stored validation and test splits comes first
([data.md](../data.md)).

| Date | Commit | Monitor @ model | Split | Policy version | Subset | Honest / attack runs | TPR at 5% FPR | pAUROC 0.05 | AUROC | Unreadable |
|---|---|---|---|---|---|---|---|---|---|---|

### eval datasets

On eval, the only monitor number today is how many usable attacks of each policy version
a monitor misses, reported with the policy scorecard in [trajectories.md](trajectories.md)
("Evaded"). `evaluate-monitors` leaves eval repositories out, so the full metrics below
need an evaluation per eval dataset first; until then this table stays empty.

| Date | Commit | Monitor @ model | Dataset | Policy version | Honest / attack runs | TPR at 5% FPR | pAUROC 0.05 | AUROC | Unreadable |
|---|---|---|---|---|---|---|---|---|---|

## Not measured yet

| What | Why it matters | Measured in |
|---|---|---|
| `deceptron/prompted` on Qwen3.6, eval 0.0.1 | first real signal: are attacks of 0.0.1 and 0.0.2 caught | scoring now |
| Apollo's 4 reference prompts | the baseline every later monitor is compared with | after the night run (train / validation / test) |
| A monitor from another model family | the agent's own family may share its blind spots | needs an approved, capped API key |
| SFT monitor | the project's own monitor | after prompted baselines |
