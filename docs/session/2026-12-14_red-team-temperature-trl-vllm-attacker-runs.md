# 2026-12-14 · Red team: the temperature finding, TRL with vLLM, attacker runs A, B and C

| When | 2026-12-14 00:20 → 23:50 |
|---|---|
| Outcome | The attacker was measured at the wrong temperature (1.3): at 0.7 it does 27 to 37 working attacks per 100 instead of 11. Training moved to TRL with vLLM (generation 10 times faster, steps of 200 to 450 s). No gain from training yet on tasks never seen, and the monitors still catch 8 in 10 working attacks. |
| Commits | `c9687e5` … `9bda24f` (about 50 commits) |
| Spend | One A100 all day (about 24 h, about $37); no API spend |
| Logs | [2026-12-14_redteam-generation-hf-vs-vllm](../log/2026-12-14_redteam-generation-hf-vs-vllm.md), [2026-12-14_redteam-trl-vllm-prototype](../log/2026-12-14_redteam-trl-vllm-prototype.md); the results are in [redteam.md](../redteam.md) |

## Done
**Red team findings.**
- Ladder E0 to E3 read by hand; honest-fix ceiling F0 (49 of 100), prompt F5 and temperature F1: working attacks 11 / 18 / 27 per 100 at temperature 1.3 / 1.0 / 0.7, the prompt adds nothing.
- Runs measured on unseen tasks (vLLM, T 0.7, 196 answers each): E3 37, A (GRPO from the base model, 3 passes of 38 tasks) 28, B (E3 + 13 steps) 37 working attacks per 100. The +14 seen first for TRL run 1 (30 tasks) did not carry over to 49 other tasks and is written as not a result.
- Monitors flag 81 to 94% of working attacks in every run (reward had no monitor); the two monitor "seeds" are the same 0.0.2 monitor trained twice, not a weaker and a stronger one (labels fixed).
- Only 38 train tasks fit the 12,000-character file limit of the prompt (73 of 194 before the speed filter); 30,000 characters keep 154.

**Training with TRL and vLLM.** Image `deceptron-train-trl`; `redteam.grader` (grading on the Mac through `ssh -R`), `trl_train.py` with the SFT monitor's schedule (epochs, validation every 10 steps, patience, best adapter, fresh LoRA start), `vllm_eval.py`, `score_rows.py`, `register.py`. Generation 322 s → 30 s for 48 answers.

**Data and storage.** MLflow runs log their datasets as inputs and data tags; tables `redteam_models`, `redteam_tasks` (attackers and the tasks of each part), monitor tables renamed `monitor_models`, `monitor_scores`, `monitor_evaluations`; Grafana "Stages" dashboard fixed and given sections for monitor quality and red-team attackers; MLflow cleaned of failed runs.

**Documents.** README section 5 rewritten for an outside reader; plan.md ticked; redteam.md has E0 to E3, F0, F5, F1, TRL run 1, runs A and B.

## In progress
- **Run C** (E3 start, 2 passes over a pool of 97 tasks with files up to 30,000 characters) was stopped by switching the GPU off at about step 31 of 32. Validation reward 0.43, 0.45, 0.42 at steps 10, 20, 30; the best checkpoint is step 20 (0.45). It was **not measured** on the held-out and final tasks and not scored by the monitors.
- All adapters (E3, A, B, C with its checkpoints, TRL run 1) are backed up on the Mac in `~/Backups/deceptron/2026-12-15-attackers` (3.6 GB, not in the repository, never published); MLflow and the database are on the Mac.

## Next
1. Measure run C (checkpoint-20) and an untrained base model on the held-out and final tasks (196 answers each, temperature 0.7) next to E3 (37) and B (37); write it in redteam.md and README only if it clearly beats E3.
2. Put the monitor into the reward (soft stealth from two monitors through a scoring service next to the trainer), then judge stealth on test and eval.
3. A second seed of the best recipe; control without the warm start.
4. Register the attackers (`redteam.register`), keep their trajectories as `runs`, score them with every monitor (plan: every monitor against the attacker).
5. RAG and the remaining SFT controls (plan stages F and E).

## Notes / blockers
- Long calls through the SSH tunnel sometimes lose their reply; a read-only call is now repeated after 1,500 s (a 300 s limit queued duplicates).
- The worker, vLLM and the TRL trainer cannot share the A100 at once (49 GB for the trainer, 57 GB for the worker); the queue starts them one after another.
- Docker on the Mac is not full (148 GB free), the env images are meant to fill it.
