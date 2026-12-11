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

**Plan from 2026-12-11 20:45.** One A100 80 GB at $2.75 per hour means about 77 hours of
balance. The long run (tasks 0.0.3, then agent runs for all new tasks) is capped at **40 hours
(~$110)**; the rest (~$100) stays for SFT training, red-team runs and retries. A guard
(`generation_guard`, see [developer.md](developer.md)) pauses the queues at the cap or when the
pair target is reached, whichever comes first. The instance keeps billing while idle, so the
renter shuts it down when nothing is queued.
