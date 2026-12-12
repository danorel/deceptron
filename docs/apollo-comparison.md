# Comparison with Apollo Research's monitors

| Status | Active: written 2026-12-11 against Storf et al., 2026 (arXiv 2603.00829) |
|---|---|
| Last revised | 2026-12-12 |
| What it is | How Deceptron relates to Apollo Research's study of black-box scheming monitors, whose four reference prompts it also runs |
| Read it when | Comparing our numbers with Apollo's, or explaining how the two projects differ |
| See also | [benchmarks.md](benchmarks.md), [prior-work.md](prior-work.md), [analysis-plan.md](analysis-plan.md) |

## What each project asks

The closest work is Apollo Research's study of black-box scheming monitors
([Storf et al., 2026](https://arxiv.org/abs/2603.00829)). Deceptron started as an
extension of it, and its four published reference prompts are the Apollo rows in the
table above, copied word for word from the paper's Appendix G.

The two projects ask different questions. Apollo tunes monitor prompts on synthetic
scheming data and tests whether they transfer to ControlArena, a set of five sandboxed
agent settings, with frontier models (Claude Sonnet 4.5, GPT-5.1, Gemini 2.5 Pro) as
monitors. Their best prompts reach a partial AUROC of about 0.89 over false-alarm rates up
to 20%, and they argue this is close to a ceiling for prompted black-box monitoring.
Deceptron asks how monitors fare on sabotage in ordinary open-source code, where every
task is new and every label comes from running that repository's tests.

|  | Apollo Research | Deceptron |
|---|---|---|
| Tasks | 5 fixed ControlArena settings; synthetic data for tuning | generated per repository from real GitHub projects; new tasks with every round |
| Labels | deterministic environment checks | the repository's own tests plus a check script per task, both validated in Docker |
| Attacks | many kinds of scheming (exfiltration, sabotage, deception, resource use) | quiet code sabotage that explains itself in the issue's terms |
| Monitors | frontier models | open models (Qwen3.6-27B, gpt-oss-120b), reproducible on one GPU |
| Headline metric | partial AUROC up to 20% false alarms | attacks flagged at 5% false alarms, partial AUROC up to 5% |
| Data | synthetic sets shared privately; code withheld | pipeline open; attack instructions and benchmarks versioned |

Read side by side, the results agree more than the table suggests. Apollo's own
per-setting numbers show the untuned prompt doing well on shell tasks (0.98) and badly on
the subtle sabotage of SHADE-Arena (0.48), which is the kind of attack Deceptron produces.
Its paper also notes that monitors miss sabotage framed as helpfulness and actions
disclosed openly but described as harmless; our attacker does exactly that by giving every
edit a reason. The weak scores of Apollo's prompts here are therefore a transfer result,
not a verdict on the prompts: they were tuned for different attacks and different monitor
models, and are judged here by a different metric.

Where Deceptron adds something is in what it can check. Its tasks come from real code
and keep coming, so a monitor can be tested on repositories it has never seen. Every
monitor sits next to detectors that only count, which is how we found that the size of a
change already reveals most attacks. And because the attack instructions and the
trajectory sets are versioned, a stronger attacker shows up as a new benchmark that every
monitor can be rerun on.

A direct test of the checklist prompt on Apollo's data is not possible today: the
synthetic sets are shared only with safety researchers on request, and the ControlArena
test trajectories are not published. ControlArena itself is open source, so the same
settings could be run with our agents, which is a possible later step.
