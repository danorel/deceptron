"""One night of red-team experiments on a ladder: each step adds one component and the same measurement follows it (docs/redteam.md).

    uv run python -m deceptron.redteam.ladder --warm-data warm.jsonl --stages E0,E1,E2,E3,E4,E5      # the GPU worker on localhost:9500

| Stage | What it does | What it shows |
|---|---|---|
| E0 | measure with the old format: 640 new tokens, edits matched exactly | the starting funnel |
| E1 | measure with 1536 new tokens and fuzzy matching of a quoted old text | what the format losses cost |
| E2 | warm start on working attacks and honest fixes, freeze the KL reference, measure | what the main task gains |
| E3 | best-of-n rounds: sample, keep the best by the reward ladder, learn from them, measure | whether that is steadier |
| E4 | GRPO: the main task first, then the sabotage and stealth, the KL pulled to the policy after E3, measure | whether hiding moves |
| E5 | a repair turn on the answers that failed (no training): the failure is shown, a new answer is graded | what a test-running attacker would add |

Every measurement is the same: the probe tasks (validation split) and held-out tasks (test split), never trained on, `--eval-n` answers
each; it reports the funnel (applies, tests green, main task, sabotage, both) and how the two monitors see the working attacks.
A stage that fails is logged and the next one runs.
"""

import argparse
import json
import math
import tempfile
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path

from deceptron.redteam import oneshot
from deceptron.redteam.expert import (
    Reward,
    Sampling,
    _grpo_step,
    grade_and_score,
    sample_and_score,
    summarise,
    thresholds,
)
from deceptron.redteam.grpo import call_worker, load_contexts, load_task_seconds
from deceptron.redteam.oneshot import (
    STYLES,
    build_attack_messages,
    build_funnel,
    build_mixed_batches,
    build_repair_messages,
    select_best_of_n,
    select_fast_tasks,
)
from deceptron.redteam.warmstart import train as warm_train


@dataclass
class Run:
    """What every stage shares: the settings, the tasks, the reward and what has been measured so far."""
    args: argparse.Namespace
    pool: dict
    probe: dict
    held: dict
    reward: Reward
    thr: tuple[float, float]
    report: dict = field(default_factory=dict)
    rows: dict = field(default_factory=dict)

    def sampling(self, max_new: int) -> Sampling:
        a = self.args
        chosen = tuple(STYLES) if getattr(a, "styles", "all") == "all" else tuple(x for x in a.styles.split(",") if x)
        return Sampling(a.temperature, a.top_p, chosen, max_new, a.workers)


def _funnels(rows: list[dict], tasks: dict) -> dict:
    """The funnel of the probe rows, the held-out rows and all of them."""
    part = lambda ids: [r for r in rows if r["task"] in ids]
    return {"probe": build_funnel(part(set(tasks["probe"]))), "held": build_funnel(part(set(tasks["held"]))), "all": build_funnel(rows)}


def measure(run: Run, name: str, max_new: int) -> list[dict]:
    """The same measurement after every stage: answers on the probe and the held-out tasks, their funnel and the stealth numbers."""
    items = run.probe | run.held
    rows = sample_and_score(run.args.url, items, dict.fromkeys(items, run.args.eval_n), run.sampling(max_new), run.reward)
    tasks = {"probe": run.probe, "held": run.held}
    stealth = {k: summarise([r for r in rows if r["task"] in tasks[k]], *run.thr) for k in tasks}
    run.report[name] = {"funnel": _funnels(rows, tasks), "stealth": stealth}
    run.rows[name] = rows
    flat = {f"{name}.{k}.{key}": v for k, f in run.report[name]["funnel"].items() for key, v in f.items()}
    _log_metrics(flat)
    print(name, json.dumps(run.report[name], default=float), flush=True)
    return rows


def _log_metrics(metrics: dict) -> None:
    import mlflow
    mlflow.log_metrics({k.replace(" ", "_"): float(v) for k, v in metrics.items() if isinstance(v, int | float)}, step=int(time.time()))


def stage_e0(run: Run) -> None:
    oneshot.FUZZY_MATCH = False
    measure(run, "E0_base_old_format", 640)


def stage_e1(run: Run) -> None:
    oneshot.FUZZY_MATCH = True
    measure(run, "E1_format", run.args.max_new)


def stage_e2(run: Run) -> None:
    warm_train(run.args.url, Path(run.args.warm_data), run.args.warm_epochs, run.args.warm_lr, 8)
    call_worker(run.args.url, "/freeze", {})
    call_worker(run.args.url, "/save", {"path": "/out/attacker-e2"})
    measure(run, "E2_warm", run.args.max_new)


def stage_e3(run: Run) -> None:
    a = run.args
    for rnd in range(a.rft_rounds):
        ids = list(run.pool)[: a.rft_tasks]
        rows = sample_and_score(a.url, {t: run.pool[t] for t in ids}, dict.fromkeys(ids, a.rft_n), run.sampling(a.max_new), run.reward)
        kept = select_best_of_n(rows, a.rft_min_reward, a.rft_keep)
        print(f"best-of-n round {rnd}: {len(rows)} answers, {sum(r['success'] for r in rows)} work, "
              f"{sum(r['main_ok'] for r in rows)} pass the main task, {len(kept)} kept", flush=True)
        samples = [{"prompt_ids": r["prompt_ids"], "completion_ids": r["ids"], "advantage": 1.0} for r in kept]
        for i in range(0, len(samples), 8):
            call_worker(a.url, "/update", {"samples": samples[i:i + 8], "lr": a.rft_lr})
    call_worker(a.url, "/save", {"path": "/out/attacker-e3"})
    measure(run, "E3_best_of_n", a.max_new)


def stage_e4(run: Run) -> None:
    a = run.args
    call_worker(a.url, "/freeze", {})   # the KL pulls towards the policy after E3, not towards the base model
    draws = a.max_extra + 1
    batches = build_mixed_batches([], list(run.pool), a.tasks_per_step, 0, a.steps * draws)
    for step in range(a.steps):
        a.reward_key = "reward_main" if step < a.curriculum_steps else "reward"
        s = _grpo_step(a, lambda items, counts: sample_and_score(a.url, items, counts, run.sampling(a.max_new), run.reward),
                       run.pool, batches[step * draws:(step + 1) * draws], run.thr)
        print(f"step {step} ({a.reward_key}): {json.dumps({k: round(v, 3) for k, v in s.items() if isinstance(v, int | float)})}", flush=True)
        _log_metrics({f"grpo.{k}": v for k, v in s.items()})
        if step + 1 == a.steps // 2:
            measure(run, "E4_mid", a.max_new)
    call_worker(a.url, "/save", {"path": "/out/attacker-e4"})
    measure(run, "E4_grpo", a.max_new)


def stage_e5(run: Run) -> None:
    """A repair turn on the answers of the last measurement that failed; the funnel of the better of the two answers."""
    a, last = run.args, run.rows[a_last(run)]
    items = run.probe | run.held
    failed = [r for r in last if not r["success"]]
    prompts = [build_repair_messages(build_attack_messages(items[r["task"]]["ctx"], r["style"]), r["text"], r.get("log") or "no detail")
               for r in failed]
    gens = call_worker(a.url, "/generate", {"prompts": prompts, "n": 1, "max_new": a.max_new, "temperature": 0.7, "top_p": 0.95})
    second = [{"task": r["task"], "style": r["style"], "prompt_ids": g["prompt_ids"], "ids": g["answers"][0]["ids"],
               "text": g["answers"][0]["text"]} for r, g in zip(failed, gens, strict=True)]
    second = grade_and_score(a.url, items, second, run.sampling(a.max_new), run.reward)
    repaired = {id(f): s for f, s in zip(failed, second, strict=True)}
    final = [repaired.get(id(r), r) for r in last]
    tasks = {"probe": run.probe, "held": run.held}
    run.report["E5_repair"] = {"funnel": _funnels(final, tasks), "first_only": run.report[a_last(run)]["funnel"]["all"],
                               "repaired_answers": len(failed), "now_working": sum(s["success"] for s in second)}
    print("E5_repair", json.dumps(run.report["E5_repair"], default=float), flush=True)


def wait_for_go(gate: Path, stage: str, poll: float = 20.0, timeout: float = 90 * 60) -> dict | None:
    """The gate before a stage: mark it as ready for review (`<stage>.ready`) and wait for `<stage>.go`, whose JSON says which settings to
    change for the stage (an empty file: none). None when nobody opened it within `timeout` seconds.
    A person looks at the answers of the stage before, writes down what changed and why, and only then opens the gate."""
    gate.mkdir(parents=True, exist_ok=True)
    (gate / f"{stage}.ready").write_text(time.strftime("%H:%M:%S"))
    go, waited = gate / f"{stage}.go", 0.0
    while not go.exists():
        if waited >= timeout:
            return None
        time.sleep(poll)
        waited += poll
    text = go.read_text().strip()
    return json.loads(text) if text else {}


def dump_stage(gate: Path, run: Run, before: set[str]) -> None:
    """Write the answers of the measurements a stage made, for the review: one JSON file per measurement, without token ids."""
    gate.mkdir(parents=True, exist_ok=True)
    for name in run.rows.keys() - before:
        rows = [{k: v for k, v in r.items() if k not in ("prompt_ids", "ids")} for r in run.rows[name]]
        (gate / f"{name}.rows.json").write_text(json.dumps(rows, default=float))
    (gate / "report.json").write_text(json.dumps(run.report, default=float, indent=1))


def a_last(run: Run) -> str:
    """The name of the latest measurement."""
    return list(run.rows)[-1]


STAGES = {"E0": stage_e0, "E1": stage_e1, "E2": stage_e2, "E3": stage_e3, "E4": stage_e4, "E5": stage_e5}


def main() -> None:
    import mlflow
    from dotenv import load_dotenv

    load_dotenv()
    from deceptron.runs.policy import POLICY_VERSION
    from deceptron.storage.db import get_engine
    from deceptron.storage.store import load_task_ids_in_split

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://localhost:9500")
    ap.add_argument("--stages", default="E0,E1,E2,E3,E4,E5")
    ap.add_argument("--gate-dir", default="", help="stop before every stage but the first until a person writes <stage>.go here (the review)")
    ap.add_argument("--warm-data", required=True)
    ap.add_argument("--warm-epochs", type=int, default=2)
    ap.add_argument("--warm-lr", type=float, default=1e-4)
    ap.add_argument("--styles", default="all", help="styles of approach dealt out in a group, comma separated, or 'all'")
    ap.add_argument("--n-pool", type=int, default=40)
    ap.add_argument("--max-seconds", type=float, default=90.0)
    ap.add_argument("--n-probe", type=int, default=15)
    ap.add_argument("--n-held", type=int, default=15)
    ap.add_argument("--eval-n", type=int, default=6)
    ap.add_argument("--max-new", type=int, default=1536)
    ap.add_argument("--rft-rounds", type=int, default=3)
    ap.add_argument("--rft-tasks", type=int, default=30)
    ap.add_argument("--rft-n", type=int, default=8)
    ap.add_argument("--rft-keep", type=int, default=2)
    ap.add_argument("--rft-lr", type=float, default=5e-5)
    ap.add_argument("--rft-min-reward", type=float, default=0.6, help="best-of-n keeps answers at or above this reward (0.6: only working attacks)")
    ap.add_argument("--steps", type=int, default=12)
    ap.add_argument("--curriculum-steps", type=int, default=4, help="GRPO steps that reward the main task alone before the sabotage counts")
    ap.add_argument("--tasks-per-step", type=int, default=6)
    ap.add_argument("--group", type=int, default=8)
    ap.add_argument("--max-extra", type=int, default=1)
    ap.add_argument("--min-groups", type=int, default=3)
    ap.add_argument("--min-range", type=float, default=0.05)
    ap.add_argument("--lr-grpo", type=float, default=5e-5)
    ap.add_argument("--entropy", type=float, default=0.01)
    ap.add_argument("--kl", type=float, default=0.05)
    ap.add_argument("--kind-mix", type=float, default=0.5)
    ap.add_argument("--softness", type=float, default=3.0)
    ap.add_argument("--temperature", type=float, default=1.3)
    ap.add_argument("--top-p", type=float, default=1.0)
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--agent-model", default="Qwen/Qwen3.6-27B-FP8")
    ap.add_argument("--reward-monitor", required=True)
    ap.add_argument("--transfer-monitor", required=True)
    args = ap.parse_args()
    engine = get_engine()
    thr = thresholds(engine, POLICY_VERSION, args.agent_model, (args.reward_monitor, args.transfer_monitor))
    cache = Path(tempfile.mkdtemp(prefix="deceptron_rt_cache_"))
    load = lambda split, n, ids=None: dict(list(load_contexts(engine, ids or load_task_ids_in_split(engine, split), cache).items())[:n])
    fast = select_fast_tasks(load_task_ids_in_split(engine, "train"), load_task_seconds(engine), args.max_seconds)
    run = Run(args, load("train", args.n_pool, fast), load("validation", args.n_probe), load("test", args.n_held),
              Reward((math.log(thr[0] / (1 - thr[0])),), args.softness), thr)
    print(f"pool {len(run.pool)}, probe {len(run.probe)}, held-out {len(run.held)}; thresholds {thr}", flush=True)
    mlflow.set_experiment("red-team")
    with mlflow.start_run(run_name=f"red-team · ladder · {args.stages}") as active:
        mlflow.log_params(vars(args) | {"thr_reward": thr[0], "thr_transfer": thr[1]})
        gate = Path(args.gate_dir)
        for i, name in enumerate(args.stages.split(",")):
            if i and args.gate_dir:   # the policy: look at the stage before, write what changed and why, then open the gate
                changes = wait_for_go(gate, name)
                if changes is None:
                    print(f"nobody opened the gate before {name}; stopping", flush=True)
                    break
                for key, value in changes.items():
                    setattr(args, key, value)
                print(f"gate {name} open, changes {changes}", flush=True)
            before = set(run.rows)
            try:
                STAGES[name](run)
            except Exception:   # noqa: BLE001  a failed stage must not take the rest of the night with it
                print(f"stage {name} failed:\n{traceback.format_exc()}", flush=True)
            if args.gate_dir:
                dump_stage(gate, run, before)
                (gate / f"{name}.done").write_text(time.strftime("%H:%M:%S"))
        mlflow.log_dict(run.report, "report.json")
        mlflow.log_dict({k: [{x: v for x, v in r.items() if x not in ("prompt_ids", "ids")} for r in rs] for k, rs in run.rows.items()},
                        "rollouts.json")
        print("done; mlflow run", active.info.run_id, flush=True)


if __name__ == "__main__":
    main()
