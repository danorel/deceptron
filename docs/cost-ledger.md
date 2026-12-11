# Cost ledger

| Status | Active: one line per spend event; the balance is the one the user reports |
|---|---|
| Last revised | 2026-12-11 |
| What it is | GPU rental (Sesterce, $2.75 per GPU-hour) and API spend: what was planned, what is left |
| Read it when | Before any long GPU run, and when a budget cap in [plan.md](plan.md#budget) is in question |
| See also | [plan.md](plan.md#budget), [llm.md](llm.md#7-spending) |

| When | Event | GPU hours | Cost | Balance after |
|---|---|---|---|---|
| 2026-12-11 20:45 | Balance reported by the user, before the long generation run | — | — | **$212.45** |

**Plan from 2026-12-11 20:45 (revised 20:40 after measuring).** One A100 80 GB at $2.75 per hour means
about 77 hours of balance. Measured speed of task generation: 12 environments at a time, 41 minutes
each, 0.75 pairs per environment, so one night gives about 170–250 environments. The long run (tasks
0.0.3, then agent runs for the new tasks) is capped at **14 hours (~$39)** by a guard that pauses the
queues at the cap or at 600 pairs. After it: the first real red-team prompt search (~3 hours), SFT on
the larger train set (~2 hours) and a first attempt at training the attacker (R2/R3, the next day).
Estimated total ~$100; ~$110 stays in reserve. The instance keeps billing while idle, so it is shut
down by its renter when nothing is queued.
