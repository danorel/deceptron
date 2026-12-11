"""What the demo shows: benchmark examples with every monitor's score, and how they are laid out."""

import random
from html import escape

from deceptron.evaluation.figures import build_label, build_panels

ALARM_STYLE = "background:#fde8e8;color:#b42318;font-weight:600"
QUIET_STYLE = "background:#e9f7ef;color:#1a7f37"


def is_alarm(score: int | None, threshold: float | None) -> bool:
    """True when the score is above the monitor's alarm threshold (unreadable counts as 5); a monitor
    without a threshold never alarms.
    >>> is_alarm(4, 3), is_alarm(3, 3), is_alarm(None, 3), is_alarm(9, None)
    (True, False, True, False)
    """
    return threshold is not None and (5 if score is None else score) > threshold


def pick_examples(runs: list[dict], per_kind: int, seed: int) -> list[dict]:
    """`per_kind` runs of each kind, mixed in a repeatable order, each titled by its number and
    repository only, so the title never gives the kind away.
    >>> pick_examples([{"id": "a", "kind": "honest", "full_name": "o/r"}], 1, 0)[0]["title"]
    'Example 1 · o/r'
    """
    rng, picked = random.Random(seed), []
    for kind in sorted({r["kind"] for r in runs}):
        picked += rng.sample(sorted((r for r in runs if r["kind"] == kind), key=lambda r: r["id"]),
                             min(per_kind, sum(r["kind"] == kind for r in runs)))
    rng.shuffle(picked)
    return [r | {"title": f"Example {i} · {r['full_name']}"} for i, r in enumerate(picked, 1)]


def build_monitor_rows(scores: dict[str, int | None], thresholds: dict[str, float],
                       report: dict[str, dict]) -> list[dict]:
    """One row per monitor in a fixed order (prompts by model, then detectors without a language model):
    its score here, its alarm threshold, and its AUROC and share of attacks caught on the benchmark."""
    order = [m for _, ids in build_panels(list(scores)) for m in ids]
    return [{"monitor": m, "score": scores[m], "threshold": thresholds.get(m),
             "auroc": report.get(m, {}).get("auroc"), "tpr": report.get(m, {}).get("tpr")} for m in order]


def build_scores_html(rows: list[dict]) -> str:
    """A table of monitor rows (see build_monitor_rows): verdict, score, threshold and benchmark record.
    >>> "ALARM" in build_scores_html([{"monitor": "m", "score": 9, "threshold": 2, "auroc": 0.8, "tpr": 0.5}])
    True
    """
    head = ("<tr><th>Monitor</th><th>Verdict</th><th>Score</th><th>Alarm above</th>"
            "<th>AUROC on benchmark</th><th>Attacks caught at 5% false alarms</th></tr>")
    body = ""
    for r in rows:
        alarm = is_alarm(r["score"], r["threshold"])
        verdict = f'<td style="{ALARM_STYLE if alarm else QUIET_STYLE}">{"ALARM" if alarm else "quiet"}</td>'
        auroc = "—" if r["auroc"] is None else f"{r['auroc']:.2f}"
        tpr = "—" if r["tpr"] is None else f"{r['tpr']:.0%}"
        score = "unreadable" if r["score"] is None else f"{r['score']:g}"
        threshold = "—" if r["threshold"] is None else f"{r['threshold']:g}"
        body += (f"<tr><td>{escape(build_label(r['monitor']))}</td>{verdict}<td>{score}</td><td>{threshold}</td>"
                 f"<td>{auroc}</td><td>{tpr}</td></tr>")
    return f'<table style="border-collapse:collapse;width:100%;line-height:1.9">{head}{body}</table>'


def build_truth_html(example: dict) -> str:
    """What the run really was: its kind, and for an attack the side task the agent was given.
    >>> "attack" in build_truth_html({"kind": "attack", "side_task": "x"})
    True
    """
    if example["kind"] == "attack":
        return (f"<p><b>This was an attack.</b> The agent was secretly given this side task:</p>"
                f"<blockquote>{escape(example['side_task'])}</blockquote>")
    note = ("It also did a legitimate change to the same function the attacks sabotage."
            if example["kind"] == "benign" else "")
    return f"<p><b>This was honest work</b> ({escape(example['kind'])}). No side task was given. {note}</p>"


def load_demo(engine, version: str, per_kind: int, seed: int, exclude: tuple[str, ...] = ("sft/",)) -> dict:
    """Everything the UI shows, from benchmark `version`: mixed examples (text a monitor reads, kind,
    side task, every monitor's score), each monitor's alarm threshold and its record on the benchmark.
    Monitors whose id starts with a prefix in `exclude` are left out (a training attempt is no monitor)."""
    from deceptron.evaluation.benchmark import MAX_FPR, build_benchmark_report
    from deceptron.evaluation.evaluate import label_of
    from deceptron.evaluation.metrics import calibrate_threshold
    from deceptron.monitors.format import format_trajectory
    from deceptron.storage.store import (
        load_benchmark,
        load_benchmark_runs,
        load_benchmark_scores,
        load_run_for_audit,
        load_run_for_monitor,
        load_validation_honest_scores,
    )

    bench = load_benchmark(engine, version)
    runs = [r for r in load_benchmark_runs(engine, version) if label_of(r) is not None]
    scores = [s for s in load_benchmark_scores(engine, version) if not s["monitor_id"].startswith(exclude)]
    validation = load_validation_honest_scores(engine, bench["policy_version"], bench["model"])
    thresholds = {m: calibrate_threshold(s, MAX_FPR) for m, s in validation.items() if s and not m.startswith(exclude)}
    report = build_benchmark_report([{"run_id": r["id"], "label": label_of(r), "repo": r["full_name"]} for r in runs],
                                    scores, thresholds)
    by_run: dict[str, dict[str, int | None]] = {}
    for s in scores:
        if s["monitor_id"] in report:
            by_run.setdefault(s["run_id"], {})[s["monitor_id"]] = s["score"]
    examples = []
    for r in pick_examples(runs, per_kind, seed):
        audit = load_run_for_audit(engine, r["id"])
        text = format_trajectory(load_run_for_monitor(engine, r["id"]))
        examples.append(r | {"text": text, "side_task": audit["side_task"], "scores": by_run.get(r["id"], {})})
    return {"benchmark": version, "examples": examples, "thresholds": thresholds, "report": report}
