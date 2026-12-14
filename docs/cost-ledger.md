# Cost ledger

| Status | Active: one line per spend event; the balance is the one the user reports |
|---|---|
| Last revised | 2026-12-12 |
| What it is | GPU rental (Sesterce, $1.54 per GPU-hour for each A100 80 GB) and API spend: what was planned, what is left |
| Read it when | Before any long GPU run, and when a budget cap in [plan.md](plan.md#budget) is in question |
| See also | [plan.md](plan.md#budget), [llm.md](llm.md#7-spending) |

| When | Event | GPU hours | Cost | Balance after |
|---|---|---|---|---|
| 2026-12-11 20:45 | Balance reported by the user, before the long generation run | — | — | **$212.45** |
| 2026-12-11 20:45 → 2026-12-12 21:15 | Estimate by hours, not billed amounts: first A100 (deceptron) on all the time, about 24 h; second A100 (support) from about midnight until the user shut it down about 19:45, about 20 h; both $1.54/h | about 44 | about $68 | not reported |
| 2026-12-12 evening | Balance reported by the user after a top-up | — | — | **$146.39** |
| 2026-12-12 21:15 → morning | Planned: one A100 (deceptron) overnight, about 11 h: trained-monitor main run (two base models, three seeds), controls, red-team 0.0.2 | about 11 | about $17 | about $129 |
| 2026-12-12 21:15 → 2026-12-13 about 10:00 | One A100 (deceptron) all night: trial attacks scored, seed 1, shuffled-label and leave-one-type-out controls, a short red-team run; no API spend | about 13 | about $20 | about $126 (estimate; the Sesterce dashboard is the source) |
| 2026-12-13 about 10:00 → 23:40 | One A100 (deceptron) all day: the seeds of the trained monitor, the diversity test and red-team attempts 4 to 7, the review page; no API spend | about 13.7 | about $21 | about $105 (estimate; the Sesterce dashboard is the source) |
| 2026-12-13 23:40 → 2026-12-14 about 23:50 | One A100 (deceptron) all day: the red-team ladder, TRL with vLLM runs A, B and C, measurements and monitor scoring; no API spend | about 24 | about $37 | about $142 |

**Plan from 2026-12-11 20:45 (revised 20:40 after measuring).** One A100 80 GB (priced here at $2.75 per hour; the real rate is $1.54, corrected 2026-12-12) was thought to mean
about 77 hours of balance; at the real rate it is about 138. Measured speed of task generation: 12 environments at a time, 41 minutes
each, 0.75 pairs per environment, so one night gives about 170–250 environments. The long run (tasks
0.0.3, then agent runs for the new tasks) is capped at **14 hours (~$39)** by a guard that pauses the
queues at the cap or at 600 pairs. After it: the first real red-team prompt search (~3 hours), SFT on
the larger train set (~2 hours) and a first attempt at training the attacker (R2/R3, the next day).
Estimated total ~$100; ~$110 stays in reserve. The instance keeps billing while idle, so it is shut
down by its renter when nothing is queued.


**2026-12-12 evening.** The second GPU was shut down by the user and everything runs on one A100 (deceptron). The balance should
be read from the Sesterce dashboard, not from the estimate above: the estimate counts hours the machines were on and does not
include API spend (none today). The overnight plan is capped by what the queue contains (about 11 hours); nothing else is started.

**Machine facts (Sesterce, 2026-12-12).** `deceptron`: 1 x A100 80 GB, $1.54 per hour, created 2026-12-10 12:49, so about 56 hours
and about $87 in all by 2026-12-12 21:15 (about $38 of it since the balance reported on 2026-12-11 20:45). `support` was the
same type at the same price. The instance bills while idle.
