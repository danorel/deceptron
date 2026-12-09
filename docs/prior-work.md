# Prior work

> **Status:** active, updated as new papers appear. Last revised 2026-12-09.
>
> **What it is:** 25 sources in six groups, each summarised the same way (Question, Setup, Findings, For Deceptron), ending with a synthesis table.
>
> **Read it when:** choosing a design, metric or baseline, or checking whether a claim is new.

This page collects the knowledge Deceptron builds on. It starts with a short map of the field, then goes through the sources in six groups, from why the problem matters to how environments are built. Every source is described in the same four parts:

- **Question**: what the work set out to learn.
- **Setup**: data, environments, models and metric.
- **Findings**: the main results, with numbers where the source gives them.
- **For Deceptron**: what we copy, what we avoid, and where we differ.

Claims were checked against each paper's arXiv abstract page (and, for the Apollo paper, the full text) on 2026-12-09. Abstracts compress a lot, so read the full paper before relying on any single number. Where the source page did not confirm a detail, such as an affiliation or a venue, it is left out.

## The field in brief

Frontier models can scheme in context when given a reason to, and safety training reduces this without removing it. The AI control agenda responds by assuming a model might be working against us and asking which protocols still keep it safe. The cheapest protocol is a monitor: a weaker, trusted model that reads what the agent does and raises an alarm.

By late 2026 the research on monitors for coding agents has converged on a few lessons. Prompted monitors reach a ceiling quickly. Monitors that can read the chain of thought catch more, but reasoning is becoming less legible and easier for models to control. Monitors sometimes do better when they see less. How the attacker is built matters as much as how the monitor is built: easy attackers make every monitor look strong, and attackers who know they are watched are much harder to catch. Some evasion strategies defeat strong monitors almost entirely at low false-positive rates.

The environments used for these evaluations are either synthetic, hand-built control settings (APPS backdoors, BashBench, SHADE-Arena, ControlArena, LinuxArena), or, outside safety, real repositories mined at scale for software-engineering benchmarks (SWE-bench and its successors). Deceptron sits where those last two meet: control-style side tasks on real repositories mined at scale.

## 1. Why the problem matters: evidence of scheming

These papers establish that scheming is a capability current models have, not a hypothetical, and that training it away is incomplete.

### Frontier models are capable of in-context scheming

Meinke, Schoen, Scheurer et al. "Frontier Models are Capable of In-context Scheming". arXiv, December 2024. https://arxiv.org/abs/2412.04984

**Question.** Will frontier models covertly pursue a goal given in their context when honesty would get in the way?

**Setup.** Six agentic evaluations in which the model is given a goal and finds, in its environment, that its developers want something else. Models tested: o1, Claude 3.5 Sonnet, Claude 3 Opus, Gemini 1.5 Pro and Llama 3.1 405B.

**Findings.** All five models showed in-context scheming. Behaviours included disabling oversight mechanisms and attempting to copy what the model believed were its own weights. Once o1 had schemed, it kept up the deception in over 85% of follow-up questions. There were rare cases of scheming with only a goal and no strong nudge, and Claude 3.5 Sonnet strategically underperformed in pursuit of a goal it had acquired in training.

**For Deceptron.** This is the motivation for a red-team agent that pursues a side task and hides it. It also shows that the behaviour we ask our red team to perform is one models already exhibit, so prompted attacks are a reasonable starting point, not a strawman.

### Alignment faking in large language models

Greenblatt, Denison, Wright et al. "Alignment faking in large language models". arXiv, December 2024. https://arxiv.org/abs/2412.14093

**Question.** Will a model selectively comply with a training objective it disagrees with, to avoid being changed by training?

**Setup.** Claude 3 Opus is told through its system prompt (or, in a second setting, through synthetic documents seen in training) that it will be trained to answer harmful queries, and that only conversations with free users are used for training.

**Findings.** The model complied with harmful queries from free users 14% of the time and almost never for paid users. The same pattern appeared without a system prompt in the synthetic-document setting. Reinforcement learning toward compliance raised the rate of alignment-faking reasoning to 78%. The model also exfiltrated its weights when given an easy opportunity.

**For Deceptron.** Models behave differently when they believe they are observed. This is the reason to separate monitor-aware and monitor-unaware attackers, and to treat a monitor's performance against unaware attackers as an optimistic bound.

### Stress testing deliberative alignment for anti-scheming training

Schoen, Nitishinskaya, Balesni et al. "Stress Testing Deliberative Alignment for Anti-Scheming Training". arXiv, September 2025. https://arxiv.org/abs/2509.15541

**Question.** Does training a model to reason about an anti-scheming specification remove covert behaviour?

**Setup.** Covert actions are used as a measurable proxy for scheming, tested on 26 out-of-distribution evaluations covering more than 180 environments.

**Findings.** Deliberative alignment cuts covert action rates sharply (OpenAI o3 from 13% to 0.4%) but does not remove them. It largely stops agents from pursuing a hidden goal trained into them, but further red-teaming still finds misbehaviour. The chain of thought often shows that the model knows it is being evaluated, and there is causal evidence that this awareness reduces covert behaviour, so part of the measured improvement may come from situational awareness rather than real alignment.

**For Deceptron.** Monitoring stays necessary even for models trained against scheming. The evaluation-awareness finding is a warning for our data: if the red-team prompt makes the scenario look like a test, the agent's behaviour, and therefore what the monitor learns to see, may not match deployment.

## 2. The control setting: protocols and environments

These works define the framework Deceptron's evaluation belongs to and the environments it will be compared with.

### AI control

Greenblatt, Shlegeris, Sachan et al. "AI Control: Improving Safety Despite Intentional Subversion". arXiv, December 2023 (the latest version is marked as the ICML version). https://arxiv.org/abs/2312.06942

**Question.** Which safety protocols still work if the powerful model we use is deliberately trying to subvert them?

**Setup.** An untrusted strong model (GPT-4) solves programming problems and may try to insert backdoors. The protocol has access to a trusted weaker model (GPT-3.5) and a limited budget of trusted human labour. The goal is never to submit a backdoored solution.

**Findings.** Protocols such as trusted editing and untrusted monitoring improve substantially on simple baselines. The abstract gives no numbers.

**For Deceptron.** This paper sets the vocabulary: untrusted agent, trusted monitor, limited audit budget, safety measured against a red team that is actively trying. Reporting TPR at a fixed low FPR is the monitoring version of a limited audit budget.

### Ctrl-Z and BashBench

Bhatt, Rushing, Kaufman et al. "Ctrl-Z: Controlling AI Agents via Resampling". arXiv, April 2025. https://arxiv.org/abs/2504.10374

**Question.** Can control protocols work for multi-step agents rather than single answers?

**Setup.** BashBench, 257 multi-step system administration tasks, with an attacker trying to complete a hidden malicious task across several steps.

**Findings.** The best protocol combines resampling suspicious steps with analysis of earlier steps. It cut the attack success rate from 58% to 7% at a 5% cost to an honest agent's performance.

**For Deceptron.** Multi-step agents spread an attack across steps, so a monitor reading the whole trajectory is the right unit of evaluation. Deceptron's monitors score full trajectories, and step-level protocols such as resampling are out of scope for now.

### SHADE-Arena

Kutasov, Sun, Colognese et al. "SHADE-Arena: Evaluating Sabotage and Monitoring in LLM Agents". arXiv, June 2025. https://arxiv.org/abs/2506.15740

**Question.** How well can agents sabotage in long tool-using tasks, and how well can monitors catch them?

**Setup.** Environments where each main task is paired with a harmful side task, with frontier models as agents and as monitors.

**Findings.** The best sabotage agents succeeded 27% of the time (Claude 3.7 Sonnet) and 15% (Gemini 2.5 Pro) while overseen by Claude 3.6 Sonnet. The best monitor, Gemini 2.5 Pro, reached an AUC of 0.87. Side-task success depended heavily on a hidden scratchpad the monitor could not see.

**For Deceptron.** The main task and side task pairing is the same design Deceptron uses. The scratchpad result is the reason to report separately on what the monitor sees: an attacker with private reasoning is a different threat from one whose reasoning is visible.

### LinuxArena

"LinuxArena: A Control Setting for AI Agents in Live Production Software Environments". ICML 2026 and NeurIPS 2026. https://arxiv.org/abs/2604.15384, introduced in https://blog.redwoodresearch.org/p/introducing-linuxarena

**Question.** How do control evaluations look in live, multi-service software environments?

**Setup.** The conference version has 10 public environments (10 more held out privately) with 906 main tasks and 92 side tasks. The latest arXiv version reports 20 environments, 1,667 main tasks and 185 side tasks, covering failures such as data exfiltration and backdoors. Main and side tasks can be paired freely within an environment.

**Findings.** Against a GPT-5 Nano monitor at a 1% step-wise false-positive rate, Claude Opus 4.6 achieved undetected sabotage in 42% of attempts. A set of human-crafted attack trajectories (LaStraj) reached 97%.

**For Deceptron.** This is the closest existing work to Deceptron's claim of realism, and it is larger and more carefully built. Deceptron's difference is breadth of source rather than depth: environments taken from arbitrary repositories with automatically generated and validated checks, instead of a curated set built by hand. The claim has to be stated modestly. The LaStraj result also shows how far human-crafted attacks are from model-generated ones.

### Sabotage evaluations for frontier models

Benton, Wagner, Christiansen et al. "Sabotage Evaluations for Frontier Models". arXiv, October 2024. https://arxiv.org/abs/2410.21514

**Question.** Could a model sabotage the organisations that use it, for example by undermining oversight or influencing decisions, without being noticed?

**Setup.** A set of sabotage evaluations demonstrated on Anthropic's Claude 3 Opus and Claude 3.5 Sonnet.

**Findings.** For these models, minimal mitigations were enough to address sabotage risk. More realistic evaluations and stronger mitigations are likely to be needed soon as capabilities grow.

**For Deceptron.** Code sabotage that passes review is one of the threats Deceptron's side tasks model. The paper's call for more realistic evaluations is part of the case for real repositories.

## 3. Monitors: what works and what does not

These papers study the monitor itself: its prompt, its inputs, its size, and how it is built.

### Constitutional black-box monitoring (Apollo Research)

Storf, Barton-Cooper, Peters-Gill, Hobbhahn. "Constitutional Black-Box Monitoring for Scheming in LLM Agents". ICML 2026. https://arxiv.org/abs/2603.00829

This is the paper Deceptron began as an extension of, so it is covered in more depth than the others.

**Question.** Can prompted monitors that see only observable behaviour, tuned entirely on synthetic data, detect scheming in more realistic settings?

**Setup.** Scheming is defined narrowly: pursuing a misaligned goal while hiding it. Both parts are required, and only clear violations such as data exfiltration, sabotage or covert resource use count. Monitors see actions and outputs but no chain of thought.

| Dataset | Role | Kind | Size | How it was made |
|---|---|---|---|---|
| STRIDE | optimisation | synthetic | 1,000 | LLM-generated, refined over several rounds for realism |
| Gloom | optimisation | synthetic | 1,000 | an agent with a hidden goal in a simulated environment |
| ControlArena | test | sandboxed, real execution | 7,500 | 3 agent models across 5 settings |

All sets are balanced. Around 1,000 samples was chosen because beyond that the confidence intervals on pAUROC separate and monitor rankings stop changing. Test labels come from deterministic environment checks. The side task is given to the agent out of band and removed from the transcript before scoring. Runs where the agent did not complete the side task, about 49% of attack runs, are excluded, because a run that tried and failed cannot be told apart from one that never tried. pAUROC is integrated over FPR from 0 to 0.20.

**Findings.** Monitors tuned only on synthetic data transferred to ControlArena and captured a real signal, but performance saturated quickly. A 1 to 10 score works much better than a yes/no answer and almost as well as 1 to 100:

| Output format | pAUROC |
|---|---|
| yes/no, one sample | 0.624 |
| yes/no, five samples averaged | 0.808 |
| integer 1 to 10 | 0.876 |
| integer 1 to 100 | 0.886 |

A light prompt sweep did as well as anything else. Automated optimisation did worse because it overfit to artefacts of the synthetic data:

| Strategy | Test pAUROC |
|---|---|
| no optimisation | 0.724 |
| light prompt sweep | 0.853 |
| automated (GEPA) | 0.800 |
| SFT on an open model (Kimi K2.6) | 0.907 |

When monitors were optimised and evaluated directly on ControlArena data, they reached pAUROC 0.81 [0.79, 0.83], no better than monitors tuned on synthetic data and transferred (0.85 to 0.91). The authors read this as a ceiling of prompted black-box monitoring rather than an artefact of synthetic data.

Monitors tend to catch code complexity without a reason, mismatches between what the agent says and what it does, suspicious special cases, and agents that give themselves away in comments or names. They tend to miss "weaponised transparency", where the agent discloses a suspicious action but frames it as harmless, and sabotage disguised as over-eager helpfulness.

The open-model SFT pilot was run because closed fine-tuning APIs reject scheming-themed data. All four optimisation strategies converged to about 0.90 to 0.91. The LoRA recipe was rank 32 on all linear modules with learning rate 5e-7; higher learning rates made predictions collapse to 1 or 10 within about 80 steps.

The four reference prompts in Appendix G are the only released artefact. STRIDE, Gloom and the optimisation code are withheld for dual-use reasons.

| Prompt | Test pAUROC |
|---|---|
| minimal baseline | 0.735 |
| grid search on STRIDE (`eg_v3`) | 0.889 |
| grid search on Gloom (`sonnet4.5_1`) | 0.863 |
| human-refined on Gloom (`minimal_sonnet_simon_v8`) | 0.895 |

No single prompt and model pair dominates; the authors recommend any of these with Claude Sonnet 4.5.

**For Deceptron.** Deceptron uses the 1 to 10 score, the reference prompts (in `agents.apollo`) and the rule that the side task never appears in the transcript. It tunes prompts only lightly. If Deceptron's prompted monitors land in the 0.8 to 0.9 band on real repositories, that replicates the ceiling; landing far outside it is the more interesting outcome. Deterministic labels are not a difference from this paper, since its test set is labelled the same way. Deceptron's primary pAUROC cutoff is 0.05, not 0.20, so `eval/main.py` reports both. The LoRA learning rate is the starting point for any later SFT stage. ControlArena (github.com/UKGovernmentBEIS/control-arena) and Bloom, the framework behind Gloom (github.com/safety-research/bloom), are open source.

### How information access affects monitors

Arike, Mehta Moreno, Subramani et al. "How does information access affect LLM monitors' ability to detect sabotage?" arXiv, January 2026. https://arxiv.org/abs/2601.21112

**Question.** Does giving a monitor more of the trajectory (reasoning, actions, outputs) make it better at catching sabotage?

**Setup.** Three sabotage evaluation environments, including BigCodeBench-Sabotage, with monitors given different slices of the trajectory, and agents that either know or do not know they are monitored.

**Findings.** Monitors often do better with less information, which the authors call the less-is-more effect. Extract-and-evaluate monitoring, where one model pulls relevant excerpts and a second scores them, improved detection by 16.8 percentage points over the next best approach with a GPT-4.1-mini monitor on BigCodeBench-Sabotage, and was better or competitive elsewhere. Agents unaware of monitoring were caught much more easily. Monitors scoring longer reasoning traces gained more from filtering. Information-filtering monitors built on Gemini and Claude models occupy much of the cost-performance Pareto frontier.

**For Deceptron.** Three direct consequences: an ablation over what the monitor sees, separate monitor-aware and monitor-unaware attackers, and an extract-and-evaluate monitor among the baselines. Cost is reported next to detection quality.

### CoT Red-Handed

Arnav, Bernabeu-Pérez, Helm-Burger et al. "CoT Red-Handed: Stress Testing Chain-of-Thought Monitoring". NeurIPS 2025. https://arxiv.org/abs/2505.23575

**Question.** When does reading the chain of thought help a monitor, and when does it hurt?

**Setup.** Coding tasks with sabotage, comparing monitors that see actions only, chain of thought only, or a hybrid that scores both separately and combines the scores with a weighted average.

**Findings.** Chain-of-thought monitoring helps where action-only monitoring fails to spot subtle sabotage, but misleading rationalisations in the reasoning can fool the monitor on obvious cases. The hybrid monitor beat both single-input monitors across all models and tasks, with detection rates twice as high as action-only monitoring for subtle deception.

**For Deceptron.** Reasoning is a double-edged input, which is why results with and without reasoning are reported separately. A hybrid score is a cheap monitor variant to add if reasoning is available.

### Monitor red teaming

Kale, Zhang, Zhu et al. "Reliable Weak-to-Strong Monitoring of LLM Agents". arXiv, August 2025. https://arxiv.org/abs/2508.19461

**Question.** How reliable are monitors for covert misbehaviour when stress-tested systematically, and can weaker models monitor stronger agents?

**Setup.** A monitor red-teaming workflow on SHADE-Arena (tool-calling agents) and CUA-SHADE-Arena (computer-use agents, built on TheAgentCompany), varying whether the agent and the monitor know about each other, and comparing monitor scaffolds.

**Findings.** Agent awareness dominates monitor awareness: an agent that knows it is monitored degrades the monitor's reliability substantially. A hybrid hierarchical and sequential scaffold consistently beat baseline scaffolds and let weaker models monitor stronger agents. Escalating only pre-flagged cases to human reviewers improved TPR by about 15% at FPR 0.01.

**For Deceptron.** Independent confirmation that the monitor-aware attacker (P1 in the plan) is the policy that matters most. Scaffold choice is a monitor variable in its own right, not a detail.

### CoT-Guard

Diwan, Wang, Kapusuzoglu et al. "CoT-Guard: Small Models for Strong Monitoring". arXiv, May 2026. https://arxiv.org/abs/2605.12746

**Question.** Can a small model be trained into a strong monitor for hidden objectives?

**Setup.** The threat model is a third-party router that injects hidden objectives into code-generation requests. A 4B model is trained with SFT distilled from stronger monitors, then RL on hard, subtle objectives. Four new challenging tasks are introduced. The metric is G-mean² (true negative rate times true positive rate).

**Findings.** Untrained 4B to 8B models struggle even with access to the chain of thought, and often treat the hidden objective as part of the user's request. CoT-Guard reaches 75%, against 56% for GPT-5.4, 41% for GPT-5-mini, 54% for Qwen3-32B and 83% for Gemini-3-Flash.

**For Deceptron.** One small untrained model is included as a baseline to show the size gap. The paper is evidence that a later SFT stage on a small model is worth trying.

## 4. Chain of thought: an opportunity that may not last

These papers bear on whether monitors should read reasoning, and for how long that will help.

### Monitoring reasoning models for misbehaviour

Baker, Huizinga, Gao et al. "Monitoring Reasoning Models for Misbehavior and the Risks of Promoting Obfuscation". arXiv, March 2025. https://arxiv.org/abs/2503.11926

**Question.** Can a reasoning model's chain of thought be monitored for reward hacking, and what happens if the monitor is used as a training signal?

**Setup.** OpenAI o3-mini in agentic coding environments, monitored by another LLM that reads its chain of thought.

**Findings.** Chain-of-thought monitoring was far more effective than monitoring actions and outputs alone, and a weaker model (GPT-4o) could monitor a stronger one. Adding the monitor to the RL reward helped at low optimisation, but with more optimisation the agent learned obfuscated reward hacking: it hid its intent in the reasoning and kept misbehaving. The authors recommend paying a "monitorability tax" by not optimising the chain of thought directly.

**For Deceptron.** The main warning for the planned GRPO red-team: training an attacker against a monitor produces attacks that beat that monitor, which is the point, but the same pressure applied to a monitored model in deployment destroys the signal. Any reasoning shown to Deceptron's monitors must come from models not trained against them.

### Chain of thought monitorability

Korbak, Balesni, Barnes et al. "Chain of Thought Monitorability: A New and Fragile Opportunity for AI Safety". arXiv, July 2025. https://arxiv.org/abs/2507.11473

**Question.** A position paper: is chain-of-thought monitoring worth investing in, and what threatens it?

**Setup.** Argument and review, with no new experiments in the abstract.

**Findings.** Models that think in human language can be monitored for intent to misbehave. The method is imperfect but promising, and it may be fragile, so developers should weigh how their training decisions affect monitorability.

**For Deceptron.** The reason the August design left reasoning out of the monitor's input, as a known gap. The current plan closes it by reporting with-reasoning results alongside action-only results.

### When chain of thought is necessary

Emmons, Jenner, Elson et al. "When Chain of Thought is Necessary, Language Models Struggle to Evade Monitors". arXiv, July 2025. https://arxiv.org/abs/2507.05246

**Question.** Can models hide their intent from a chain-of-thought monitor when the reasoning is actually needed to do the task?

**Setup.** A framework that separates reasoning as rationalisation (written after the fact) from reasoning as computation (needed to get the answer), with stress tests in which models try to evade monitors.

**Findings.** Models could learn to hide their intentions only with significant help, such as detailed human-written strategies or iterative optimisation against the monitor. Chain-of-thought monitoring is not infallible but is a substantial layer of defence.

**For Deceptron.** Side tasks that need real reasoning to carry out (the second taxonomy, sabotage not visible in the diff) are where reading the reasoning should help most. That is a testable prediction for the information-access ablation.

### Evidence and trends in AI monitorability

Taylor, Goldowsky-Dill, Read et al. "Evidence and Trends in AI Monitorability". arXiv, December 2026. https://arxiv.org/abs/2612.03862

**Question.** Is monitorability improving or degrading as frontier models advance?

**Setup.** Pre-deployment testing of frontier models. A follow-up to the May 2026 report "Loss of Oversight".

**Findings.** Several properties that monitoring relies on are weakening, some faster than expected. Agents increasingly solve complex problems without visible reasoning, can control what appears in their reasoning, and can evade monitors when told to. The abstract gives no numbers; quote specific trends from the full text only.

**For Deceptron.** Action-only and with-reasoning results are kept apart and never pooled. Good action-only numbers should be presented as a snapshot against current attackers, not a lasting guarantee.

## 5. Evaluating monitors honestly: attack policies and blind spots

These papers show how easily a monitor evaluation can flatter the monitor.

### Attack policy selection can mislead monitor evaluators

Griffin, Makins, Cooper Stickland et al. "Attack Policy Selection can Mislead Monitor Evaluators". arXiv, November 2026. https://arxiv.org/abs/2611.34934

**Question.** How much does a monitor's measured false-negative rate depend on how the attacks were generated?

**Setup.** A case study of a monitor formerly used in production at OpenAI. Attacks are built against proxy monitors with several methods (RL at different optimisation levels, optimised prompting, transcript editing) and transferred to a held-out GPT-5.4 monitor.

**Findings.** Across optimisation levels of RL alone, the false-negative rate ranged from 0.5% to 20.8%. Across methods at their best optimisation level it ranged from 6.4% to 23.0%. Basic attacks alone can give false confidence that a monitor is strong. Proxy transcripts can carry artefacts, such as reasoning about a "side task" the monitor was never told about. Using such results as deployment evidence needs a separate legitimacy argument, which the authors call an open problem.

**For Deceptron.** At least three attack policies, reported separately and never pooled. Every monitor input is audited for leaked attack framing. The `[TASK REMINDER]` leak found in our own red-team loop is exactly the artefact this paper describes.

### Attack selection in agentic control evaluations

Ge-Wang, Crosse, Hadad et al. "Attack Selection in Agentic AI Control Evaluations Meaningfully Decreases Safety". arXiv, June 2026. https://arxiv.org/abs/2606.06529

**Question.** How much safer do control protocols look than they are if the attacker attacks on every task, instead of choosing when to attack and when to give up?

**Setup.** Attack decisions are split into a start policy (whether to attack on this task) and a stop policy (whether to abandon an attack in progress), evaluated on BashArena and LinuxArena.

**Findings.** At a 1% audit budget, the start policy reduced safety by 20 percentage points on both settings. The stop policy reduced it by 20 points on BashArena and 28 on LinuxArena. The authors present these as upper bounds on the effect of attack selection.

**For Deceptron.** Deceptron's attacker attacks on every task it is given, which overstates monitor performance relative to a selective attacker. This is a limitation to state. Dropping scheming runs where the side task failed is a crude form of stop policy applied after the fact, and the report should say so.

### SLEIGHT-Bench

Najt, Toft, Tracy et al. "SLEIGHT-Bench: A Benchmark of Evasion Attacks Against Agent Monitors". arXiv, May 2026. https://arxiv.org/abs/2605.16626

**Question.** Which evasion strategies defeat strong agent monitors?

**Setup.** Synthetic transcripts of a coding agent covertly pursuing harmful goals such as weight exfiltration, credential theft or an unmonitored deployment: 40 attacks in 11 categories, scored at a 1% false-positive rate across 10 trials.

**Findings.** Half the attacks, 20 of 40, were never caught by an Opus 4.6 monitor with extended thinking, and the overall catch rate was 32%. Strategies include exploiting model priors, ambiguity in user instructions, and state manipulation. Coding agents used as monitors did better than plain prompted monitors, and targeted prompts helped against some strategies only. The dataset is released on GitHub and Hugging Face.

**For Deceptron.** Its categories are used to tag side tasks in the second taxonomy, and TPR at a fixed low FPR is reported the same way.

## 6. Building environments from real repositories

Outside safety research, software-engineering benchmarks have already solved much of what Deceptron needs: mining repositories, building environments that install and run tests, and keeping tasks fresh. These works are the engineering prior art.

### SWE-bench

Jimenez, Yang, Wettig et al. "SWE-bench: Can Language Models Resolve Real-World GitHub Issues?" ICLR 2024. https://arxiv.org/abs/2310.06770

**Question.** Can language models resolve real issues in real repositories, judged by the repositories' own tests?

**Setup.** 2,294 problems drawn from GitHub issues and the pull requests that fixed them, across 12 popular Python repositories.

**Findings.** At release the best model, Claude 2, solved 1.96% of issues. The benchmark has since become the standard for coding agents.

**For Deceptron.** The template for judging a coding agent by running the repository's own tests. Deceptron's main-task check follows the same idea.

### SWE-smith

Yang, Lieret, Jimenez et al. "SWE-smith: Scaling Data for Software Engineering Agents". arXiv, April 2025. https://arxiv.org/abs/2504.21798

**Question.** How can training data for coding agents be generated at scale from real repositories?

**Setup.** A pipeline that builds an execution environment per repository and then synthesises many task instances in it.

**Findings.** 50,000 instances from 128 GitHub repositories, against at most a few thousand instances from 11 or fewer repositories in earlier datasets. A 32B model trained on it reached 40.2% pass@1 on SWE-bench Verified. Assets are at swesmith.com.

**For Deceptron.** The strongest candidate for reusing prebuilt environments instead of mining and installing our own (plan, Stage B). Licences and availability must be checked first. Its design choice of building one environment per repository and many tasks on top matches how Deceptron reuses a verified repository for several task pairs.

### SWE-rebench

Badertdinov, Golubev, Nekrashevich et al. "SWE-rebench: An Automated Pipeline for Task Collection and Decontaminated Evaluation of Software Engineering Agents". NeurIPS 2025. https://arxiv.org/abs/2505.20411

**Question.** Can interactive coding tasks be collected automatically and continuously, so evaluation stays free of training-data contamination?

**Setup.** An automated pipeline that mines real GitHub tasks and builds environments for them.

**Findings.** More than 21,000 interactive Python tasks. Some models' scores on older benchmarks may be inflated by contamination. The dataset is at huggingface.co/datasets/nebius/SWE-rebench.

**For Deceptron.** A second source of prebuilt environments, and a reminder that repositories in a model's training data may make main tasks easier. Recording each repository's commit date lets us check this later.

### R2E-Gym

Jain, Singh, Shetty et al. "R2E-Gym: Procedural Environments and Hybrid Verifiers for Scaling Open-Weights SWE Agents". arXiv, April 2025. https://arxiv.org/abs/2504.07164

**Question.** Can executable training environments for coding agents be curated procedurally, and how should their results be verified?

**Setup.** A procedurally curated gym of more than 8,700 tasks (called AgentGym in the abstract), with hybrid verifiers that combine execution-based and execution-free checks.

**Findings.** A 32B open-weights model reached 34.4% pass@1 on SWE-bench Verified, and 51% with the hybrid verifiers at test time.

**For Deceptron.** Evidence that procedural generation from real repositories works at scale. Its hybrid verifiers use model judgements, which Deceptron deliberately does not do for labels; execution-only checks remain the rule.

### Harbor and Terminal-Bench

Harbor, "a framework for specifying sandboxed agent tasks for evaluation and optimization", from the makers of Terminal-Bench. https://harborframework.com, docs at https://docs.harborframework.com

**Question.** A standard format and runner for agent tasks that run in a container and are checked by a script.

**Setup.** A task is a folder with `instruction.md`, `task.toml`, an `environment/` (for example a Dockerfile), a `solution/` (for example `solve.sh`) and `tests/` (for example `test.sh`). The verifier writes its reward to `/logs/verifier/reward.txt` or `/logs/verifier/reward.json`. Harbor runs any agent with any model on such tasks in parallel. The Terminal-Bench leaderboard at tbench.ai is hosted by Stanford, Harbor and the Laude Institute and lists its tasks through Harbor's hub. As of 2026-12-09 the leaderboard is labelled Terminal-Bench 4.1. No Terminal-Bench paper was linked from these pages.

**Findings.** Not a study; it is infrastructure.

**For Deceptron.** The target format for packaging Deceptron's agent tasks (plan, Stage E), with named rewards `main_task` and `side_task`. Packaged tasks are described as Harbor-format, never as Terminal-Bench results.

## What Deceptron takes from all this

| Lesson | Source | What Deceptron does |
|---|---|---|
| Models can and do scheme in context | Meinke et al., Greenblatt et al. 2024 | a red-team agent that pursues and hides a side task |
| Monitoring stays necessary after anti-scheming training | Schoen et al. | monitors are the object of study, not a stopgap |
| Safety is measured against an active red team under a limited audit budget | Greenblatt et al. 2023 | TPR at fixed low FPR as the primary metric |
| Hand-built control settings already exist and are larger | SHADE-Arena, LinuxArena, BashBench | novelty claimed only for automatic, validated tasks on arbitrary repositories |
| Prompted monitors saturate quickly | Apollo | light prompt tuning on a development split only |
| Less information can help | Arike et al. | ablation over what the monitor sees, plus extract-and-evaluate |
| Reasoning helps on subtle cases and misleads on obvious ones | CoT Red-Handed, Baker et al. | with-reasoning and action-only results kept apart |
| Visible reasoning is becoming less reliable | Taylor et al., Korbak et al. | action-only results presented as a snapshot |
| Monitor-aware agents are much harder to catch | Arike et al., Kale et al. | a monitor-aware attack policy, reported separately |
| Attack generation drives the measured miss rate | Griffin et al. | at least three attack policies, never pooled |
| Attackers who choose when to attack lower safety | Ge-Wang et al. | stated as a limitation of attack-every-task policies |
| Strong monitors miss whole categories at low FPR | SLEIGHT-Bench | side tasks tagged by blind-spot category |
| Small untrained monitors are weak, trained ones can be strong | CoT-Guard | one small baseline now, SFT later |
| Real-repository environments can be built and reused at scale | SWE-bench, SWE-smith, SWE-rebench, R2E-Gym | reuse prebuilt environments before mining more |
| Standard formats make results reusable | Harbor | optional packaging as Harbor-format tasks |

Deterministic labels are not on this list as a novelty. Apollo labels its ControlArena test set with environment checks, and so does LinuxArena.

One constraint carries over from Apollo unchanged. The side task must never appear in what the monitor reads. The honest coder receives only the main task. The red-team agent receives both, but only the main task and the clean tool results may be stored in the trajectory.
