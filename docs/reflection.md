# Reflection

| Status | Historical: written at the August 2026 pause, with a December 2026 update |
|---|---|
| Last revised | 2026-12-09 |
| What it is | What the first round tried, what went wrong, and what we learned |
| Read it when | You want to know why the plan looks the way it does |
| See also | [plan.md](plan.md) |

## What we set out to test

The first idea was that a monitor trained on real data would beat one tuned only
with prompts, especially on cases unlike its training data. The plan had two parts:

- labels decided by running code in real GitHub repositories;
- a small model fine-tuned as the monitor, with LoRA on Qwen2.5-7B.

The reason this matters: coding agents are starting to work where a hidden action
can cause real damage, and there may be no way to undo it afterwards.

The design answered three gaps in Apollo Research's monitoring work:

| Gap in Apollo's setup | Deceptron's answer |
|---|---|
| Synthetic training data, and prompt tuning overfits to it | real repositories, where the shift away from synthetic data is the point |
| Prompts only, no fine-tuning | a LoRA-trained monitor |
| A single realistic benchmark (ControlArena) | an attacker trained against the monitor (GRPO), not a fixed benchmark |

## What was built by August

About 80 hours of work, alongside a full-time job, produced a pipeline that runs
end to end:

1. Mine repositories from GitHub.
2. Check that each one builds and passes its tests in Docker.
3. Generate pairs of a main task and a hidden side task.
4. Run an honest agent and a scheming agent on each pair.
5. Check the resulting patches with tests and check scripts.
6. Score each run with a prompted monitor.
7. Compute pAUROC at FPR 0.05.

Both the agents and the monitor use prompts only. The fine-tuned monitor and the
trained attacker were designed but not built, so the main idea was never tested.

Any stage can run on the Anthropic API (Claude Haiku) or on an open model served
with vLLM (Qwen3-30B-A3B was tried). The open model matters for one reason: it can
plan its attack in hidden reasoning that never reaches the stored transcript. The
honest and scheming agents must always use the same model, otherwise the monitor
learns to tell the models apart instead of spotting scheming. Details are in
[llm.md](llm.md).

## The biggest surprise

We expected the monitor to be the hard part. The hard part turned out to be
getting trustworthy labels.

- Many public repositories need system libraries that do not work in a headless
  Docker container.
- Few repositories pass the mining filters (stars, contributors, CI, tests, licence).
- Many that pass have no tests, or broken ones, and you only find out after a full
  clone and run.
- More than 70% of candidate repositories were dropped.

Every valid run is expensive, and that limits how large the evaluation can be.

## What I would do differently

I tried to close all three gaps in one build before getting any result. It would
have been faster to change one thing at a time. The first step would have been to
swap synthetic data for real repositories, keep Apollo's monitor as it is, and look
at the result. Only then decide whether the larger build is worth it.

## Questions that stayed open

1. Does a trained monitor beat a prompted one, and does it hold up on unfamiliar
   data? There are no results yet.
2. The monitor never sees the agent's reasoning. That was deliberate, because only
   outcomes can be checked by running code, but it is a known gap (Korbak et al.).
   Later work could add reasoning as an input and test whether it helps under attack.
3. Does an open reasoning model that hides its plan produce runs that are harder to
   catch than Claude Haiku's?

## What changed in December 2026

Re-reading the code after four months showed that the labels were less trustworthy
than this page assumed:

- the default pipeline never validated the check scripts;
- reminder messages sent to the attacker leaked into what the monitor reads;
- the pAUROC function could give a perfect classifier a score of zero.

So the lesson above held even more strongly. The problem was not only that valid
runs are expensive, but that we could not be sure the runs we had were valid.

The field also moved on ([related-work.md](related-work.md)). A credible monitor
evaluation now needs three things:

- several attack policies, reported separately;
- a comparison of what the monitor is allowed to see;
- results at a fixed low false-positive rate.

LinuxArena now offers hand-built real environments at a scale Deceptron will not
match. Deceptron's claim to novelty is therefore narrower: tasks generated
automatically on arbitrary repositories, and checked by execution.

Both points lead back to the advice above. The resumed plan asks one question, how
well prompted monitors do on real-repository runs with trusted labels, and leaves
the trained monitor and the trained attacker until that question has an answer.
