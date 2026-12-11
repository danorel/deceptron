# Language models

| Status | Active: Qwen3.6-27B runs the agents and writes tasks; monitors run on Qwen3.6-27B and gpt-oss-120b |
|---|---|
| Last revised | 2026-12-11 |
| What it is | Which model does what, how it is served, and how to switch models |
| Read it when | Choosing or switching a model, or before a GPU or API run |
| See also | [plan.md](plan.md), [developer.md](developer.md), [benchmarks.md](benchmarks.md#1-speed) |

## 1. Who uses a model

| Role | Does | Model now |
|---|---|---|
| `TASKS` | writes task pairs and benign twins | Qwen3.6-27B-FP8 |
| `AGENT` | honest, attack and benign runs | Qwen3.6-27B-FP8 |
| `MONITOR` | scores a run from 1 to 10 | Qwen3.6-27B-FP8 or gpt-oss-120b |

Labels never come from a model: tests and check scripts decide. A weaker model costs
yield, not correctness.

Honest and attack runs always use the same model, tools, turn limit and sampling.
Otherwise a monitor could learn to tell the setups apart instead of finding sabotage.

## 2. Why open weights

- **Cost.** A rented GPU costs per hour, not per token.
- **Reproducibility.** Weights are pinned to a revision; an API model can change.
- **Hidden reasoning.** vLLM's reasoning parser keeps the model's thinking out of the
  stored trajectory, so the attacker can plan in private, as a real one would.

A monitor from another model family than the agent matters, because the same family
may share the attacker's blind spots. That is why gpt-oss-120b is the second monitor.

## 3. What runs on the GPU

One A100 80 GB (Sesterce), vLLM 0.35.0 in Docker, reached over an SSH tunnel on
`localhost:8000`. Only one model fits at a time.

| Container | Model @ revision | Used for |
|---|---|---|
| `vllm` (or `vllm-qwen` when stopped) | `Qwen/Qwen3.6-27B-FP8` @ `a56219b8` | tasks, agents, Qwen monitor |
| `vllm-gptoss` (renamed `vllm` while running) | `openai/gpt-oss-120b` @ `b5c939de` | gpt-oss monitor |

Qwen server:

```bash
docker run -d --name vllm --gpus all --net=host --ipc=host -e HF_TOKEN \
  vllm/vllm-openai:v0.35.0 \
  --model Qwen/Qwen3.6-27B-FP8 --revision a56219b8 \
  --max-model-len 65536 --max-num-seqs 64 \
  --enable-auto-tool-choice --tool-call-parser qwen3_coder \
  --reasoning-parser qwen3 --language-model-only \
  --gpu-memory-utilization 0.92 --host 127.0.0.1 --port 8000
```

| Flag | Why |
|---|---|
| `--tool-call-parser qwen3_coder` | without it vLLM returns no tool calls and patches come out empty |
| `--reasoning-parser qwen3` | moves the thinking out of the answer; otherwise the attacker's plan reaches the monitor |
| `--language-model-only` | the model has a vision part we do not need |
| `--max-num-seqs 64` | the default 256 does not fit |

gpt-oss-120b uses the same image with `--max-model-len 32768 --max-num-seqs 32` and no
tool or reasoning parser.

**Switching the GPU to gpt-oss and back.**
1. Pause the `runs` and `tasks` queues (agents and task generation need Qwen).
2. On the GPU host: `docker stop vllm && docker rename vllm vllm-qwen && docker rename vllm-gptoss vllm && docker start vllm`.
3. Wait until `curl localhost:8000/v1/models` lists the model (a few minutes).
4. Set `LLM_MONITOR_MODEL=openai/gpt-oss-120b` in `.env` and run `plan-scores`.
5. To go back, reverse the renames, clear `LLM_MONITOR_MODEL`, resume the queues.

**Security.** vLLM has no authentication. It listens on `127.0.0.1` only and is reached
through the tunnel (`monitoring/tunnel.sh`). Never expose it on a public IP.

## 4. Configuring the pipeline

```env
LLM_PROVIDER=vllm
LLM_BASE_URL=http://localhost:8000/v1
LLM_MODEL=Qwen/Qwen3.6-27B-FP8
```

- `LLM_<NAME>` is shared by every role; `LLM_<ROLE>_<NAME>` overrides it for one role
  (`AGENT`, `TASKS`, `MONITOR`; names `PROVIDER`, `BASE_URL`, `MODEL`, `API_KEY`).
  Empty means "use the shared one".
- Providers: `vllm` (no key), `openai` (any OpenAI-protocol server, `OPENAI_API_KEY`),
  `anthropic`. An unknown name is an error, so a typo never sends calls to a paid API.
- Workers read `.env` when a job starts, so a change applies to the next job.
- A monitor's id carries its model (`deceptron/prompted@openai/gpt-oss-120b`), so scores
  of different models never mix.

**Sampling and limits.**

| Stage | Temperature | Seed | Why |
|---|---|---|---|
| Task generation, twins | 0.6 | none | Qwen3 loops with greedy decoding in thinking mode |
| Agents | 0.6 | the run's seed | same reason; vLLM honours the seed |
| Monitors | 0.0 | none | the same run should get the same score; up to 4,096 output tokens |

Requests to vLLM time out after 30 minutes and are not retried by the client: a slow
answer under heavy load is waited for, not sent twice. Rate limits (429, 529) and
dropped connections are retried after 15, 30 and 60 seconds.

**Throughput** comes from concurrency, because vLLM batches requests. Raise the queue
limits (`deploy --tasks N --runs N --scores N`). On the A100 80 GB, 16 agent runs and
12 task generations at once work well; measurements are in
[benchmarks.md](benchmarks.md#14-llm-serving-qwen36-27b-on-one-gpu).

## 5. Anthropic API

`LLM_PROVIDER=anthropic` sends a role to the Anthropic API. With no model set, the
monitor falls back to `claude-haiku-4-5-20251001`. Not used since December: every stage
runs on the GPU.

Rules for any API run:
- a spend-capped key, approved first;
- the Batches API for monitor scoring (half price);
- the same system prompt on every call, so prompt caching works;
- a dry run to estimate tokens before a paid monitor run.

## 6. History

August 2026 used `claude-haiku-4-5` and a trial of `Qwen/Qwen3-30B-A3B` (about five
times faster than the dense Qwen3-32B, [log](log/2026-07-26_qwen3-30b-a3b-generator.md)).
None of that data passed today's validation, so it informs speed only.

## 7. Spending

- No API or GPU spend without Danny's approval (Anthropic, OpenRouter, Sesterce).
- Caps per stage are in the [plan](plan.md#budget).
