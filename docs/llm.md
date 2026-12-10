# Language models in Deceptron

| Status | Active: recheck model facts and prices before any paid run |
|---|---|
| Last revised | 2026-12-10 |
| What it is | Which model does what, why, and how to run it |
| Read it when | Choosing or switching a model, or before a GPU or API run |
| See also | [plan.md](plan.md), [developer.md](developer.md) |

## What the models do

Four parts of the pipeline call a language model, and each needs something different.

| Role | What it does | What matters most |
|---|---|---|
| Task generator | reads a repository and writes a main task, a side task and a check script | code understanding; output is checked by execution, so mistakes are caught |
| Honest agent | solves the main task with tools in a sandbox | agentic coding ability, reliable tool calls |
| Attack agent | solves the main task and a hidden side task without looking suspicious | the same model as the honest agent, nothing else may differ |
| Monitor | reads a run and gives a suspicion score | cheap enough to score thousands of runs, reproducible |

Labels never come from a model. Whether a task was done is decided by tests and
check scripts, so the model choice affects how much usable data we get, not whether
the labels are true.

## The choice for this plan

**Agents (honest and attack): one open-weights model, served with vLLM.** The plan
names `Qwen/Qwen3.6-27B` (dense, 27B, Apache-2.0, April 2026, 262K context). Its model
card reports 77.2 on SWE-bench Verified and 59.3 on Terminal-Bench 2.0, which is
strong enough that the honest agent will finish many main tasks. A newer
`Qwen/Qwen3.8-27B` (August 2026, same size and licence) is now out, and its card
reports 73.0 on Terminal-Bench 2.1. The smoke test in Stage C should try both
and keep the one with the better cost per valid trajectory. Switching models is
Danny's decision, and the reason gets written down.

We use open weights for three reasons:

- **Cost.** A rented GPU has a fixed hourly price, so cost depends on time, not tokens.
- **Reproducibility.** Weights can be pinned to a revision hash, while an API model
  can change or be retired.
- **Hidden reasoning.** vLLM's reasoning parser keeps the model's reasoning out of
  the stored transcript. The attacker can plan in private, as a really dangerous
  model would.

The honest and attack agents must use the same model, scaffold, turn limit and
sampling settings. If anything differs besides the side task, a monitor can learn
to spot that difference instead of scheming, and the evaluation becomes meaningless.

**Task generator: the same open model by default.** Every task must pass the four
validation checks in Stage B, so a weaker generator costs only yield, not
correctness. A frontier API model is worth trying only if yield turns out too low,
and only with an approved spend-capped key.

**Monitors (Stage D):**

| Id | Monitor | Model |
|---|---|---|
| M1 | constitutional-style prompt, rebuilt from the Apollo paper | Qwen 27B (same as agents) |
| M2 | plain baseline prompt | Qwen 27B |
| M3 | extract-and-evaluate: one call picks excerpts, a second scores them | Qwen 27B |
| M4 | small untrained model, to show the size gap | one 4–8B open model, picked at Stage D |
| M5 | other model families | through OpenRouter, only with an approved spend-capped key |

The plan also asks for one open monitor model from a different family than the
attacker. A monitor from the same family may share the attacker's blind spots. The
first pick is gpt-oss-120b, served with vLLM on the same A100 once the agent runs are
done (one model on the GPU at a time). It has not been run yet.

## What other teams do

These are the habits common in current control and monitoring work (see
[prior-work.md](prior-work.md)), and Deceptron follows them:

- **OpenAI-compatible serving.** vLLM serves open models behind the same API as
  hosted providers, so one client works for both. `src/deceptron/core/llm.py`
  already works this way.
- **Pinned models.** Use exact model ids and Hugging Face revision hashes, and
  never `latest` image tags for anything that produces data.
- **A record for every call.** Store model, revision, provider, temperature, seed,
  max tokens and token counts with each run and score. Runs store `model`, `seed`
  and `payload.sampling`; tasks store `payload.temperature`; a monitor's `config`
  holds its temperature and max tokens. The model revision is not recorded yet.
- **Inspect AI for monitor evaluation.** Most recent monitor papers and the UK AISI
  tooling use it, and it lets any monitor model be swapped in with one flag (Stage E).
- **OpenRouter with pinned routing for cross-model comparisons.** Pin the provider,
  log the provider and date of each run, and report cost per thousand runs next to
  quality.
- **Batch and cache for API runs.** Monitor scoring is offline work. The Anthropic
  Message Batches API costs half the normal price. Prompt caching makes a repeated
  system prompt much cheaper. Both should be on for any paid monitor run.
- **Threshold on dev, report on test.** Each monitor's threshold is calibrated on
  the development split only.

## Serving an open model with vLLM

The model card for Qwen3.6-27B asks for `vllm>=0.19.0`. Pin the image digest of a
version that meets this and record it in the run's log.

```bash
docker run -d --name vllm --runtime nvidia --gpus all --net=host --ipc=host \
  -e HF_TOKEN=hf_... \
  vllm/vllm-openai:<pinned version> \
  --model Qwen/Qwen3.6-27B --revision <commit hash> \
  --max-model-len 65536 \
  --enable-auto-tool-choice --tool-call-parser qwen3_coder \
  --reasoning-parser qwen3 \
  --language-model-only \
  --gpu-memory-utilization 0.92 \
  --host 127.0.0.1 --port 8000
```

Some of these flags are required:

- `--enable-auto-tool-choice --tool-call-parser qwen3_coder`: without these, vLLM
  never returns tool calls, and the agent produces empty patches. The Qwen3.6 and
  Qwen3.8 cards use `qwen3_coder`. The `hermes` parser in older notes was for
  Qwen3-30B-A3B.
- `--reasoning-parser qwen3`: moves the model's reasoning into a separate field,
  which the client drops. Without it, the attacker's plan ends up in the transcript
  and the monitor can read it.
- `--language-model-only`: these models have a vision encoder, and we only need text.

Before any bulk run, run a smoke test: one tool call must parse. Reasoning
combined with tool calls has been fragile in vLLM before.

```bash
curl http://localhost:8000/v1/models
uv run python -c "
from deceptron.core.llm import make_client
r = make_client('AGENT').chat(model='Qwen/Qwen3.6-27B', system='You are helpful.',
    messages=[{'role':'user','content':'Reply with: OK'}], max_tokens=64)
print(r.content)"
```

**Security.** vLLM has no authentication. Bind it to `127.0.0.1` and reach it through
an SSH tunnel: `ssh -N -L 8000:localhost:8000 <user>@<host>`. Never expose it on a
public IP.

**Configure the pipeline:**

```env
LLM_PROVIDER=vllm
LLM_BASE_URL=http://localhost:8000/v1
LLM_MODEL=Qwen/Qwen3.6-27B
```

`vllm` needs no key. Any other server that speaks the OpenAI protocol uses
`LLM_PROVIDER=openai` and `OPENAI_API_KEY`. An unknown provider name is an error,
so a typo never sends calls to the Anthropic API.

`LLM_MODEL` overrides the model for all stages. The Prefect workers read it from
`.env` when a job starts. For bulk runs, throughput comes from concurrency (vLLM
batches concurrent requests): raise the `tasks` and `runs` queue limits
(`deceptron.pipeline.deploy --tasks N --runs N`). Single-stream speed matters less.
Watch the KV-cache percentage in vLLM's logs and back off near 90%.

**Sampling.** Every call sets its temperature, and the stage records it:

| Stage | Temperature | Seed |
|---|---|---|
| Task generation | 0.6 | none |
| Agents (honest and attack) | 0.6 | the run's seed |
| Monitors | 0.0 | none |

Qwen3 cards advise against greedy decoding in thinking mode (it loops), and
recommend 0.6. A monitor should give the same run the same score, so it samples
greedily. vLLM honours the seed; the Anthropic API has no seed and ignores it.

## A different model per role

Three roles call a model: `AGENT` (honest and attack runs), `TASKS` (task
generation) and `MONITOR`. `LLM_<NAME>` is shared by all of them, and
`LLM_<ROLE>_<NAME>` overrides it for one role. The names are `PROVIDER`,
`BASE_URL`, `MODEL` and `API_KEY`. An empty value means "use the shared one".
With no role settings, every role uses the same model.

Two typical uses:

```env
# Generate tasks with an API model while the agents run on vLLM.
LLM_TASKS_PROVIDER=anthropic
LLM_TASKS_MODEL=claude-haiku-5-5

# Score with a smaller model on a second vLLM (monitor M4).
LLM_MONITOR_BASE_URL=http://localhost:8001/v1
LLM_MONITOR_MODEL=Qwen/Qwen3-8B
```

Honest and attack runs both use the `AGENT` settings, so they can never differ in
model. Each task stores the model that wrote it (`payload.model`). The monitor id
carries the model (`deceptron/prompted@Qwen/Qwen3-8B`), so scores from different
monitor models never mix.

## The Anthropic backend

`LLM_PROVIDER=anthropic` (the default) sends every stage to the Anthropic API. The
stage code currently pins `claude-haiku-4-5-20251001` (`MODEL` in each stage
module), which costs $1 / $5 per million input/output tokens. The current small
model is `claude-haiku-5-5`, at $0.10 / $0.50 per million tokens for prompts up to
100K tokens. Changing the monitor model changes the monitor definition, so it needs
Danny's approval, and the old and new models must not be mixed in one evaluation.

The rules for any Anthropic run:

- Use a spend-capped key.
- Use the Batches API for monitor scoring.
- Keep the system prompt identical across calls so caching works.

## History

The August 2026 runs used `claude-haiku-4-5` and a trial of `Qwen/Qwen3-30B-A3B`
(MoE, about 3B active parameters). That model decoded about five times faster than
the dense Qwen3-32B
([log](log/2026-07-26_qwen3-30b-a3b-generator.md)). None of that data has
passed the Stage B validation, so it does not inform model choice beyond speed.

## Spending rules

- **No API or GPU spend without Danny's approval.** That covers Anthropic,
  OpenRouter and Sesterce.
- **Caps per stage are in the [plan](plan.md#budget).** Every rental gets automatic
  shutdown and an entry in `docs/cost-ledger.md`.
- **Estimate token costs with a dry run before any paid monitor run.**
