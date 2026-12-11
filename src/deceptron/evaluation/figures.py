"""Figures for the README, drawn from the database so they can be redrawn at any time.

    uv run python -m deceptron.evaluation.figures --out docs/figures

Monitors are judged on held-out repositories (the test split and the eval set) for one
policy version; each threshold is set on validation honest runs at 5% false alarms.
Colours follow the dataviz method: the Deceptron prompt in the accent hue, Apollo's
prompts in gray (context), detectors without a model in orange.
"""

import argparse
from pathlib import Path

import numpy as np
from sklearn.metrics import roc_curve

from deceptron.evaluation.benchmark import MAX_FPR, build_benchmark_report
from deceptron.evaluation.metrics import calibrate_threshold

BLUE, AQUA, ORANGE, GRAY, INK, MUTED, GRID = "#257de0", "#00b894", "#f47230", "#9a9a9a", "#191919", "#666666", "#e7e7e7"
NAMES = {"deceptron/prompted": "Deceptron prompt", "apollo/minimal_baseline": "Apollo minimal",
         "apollo/grid_search_stride": "Apollo stride", "apollo/grid_search_gloom": "Apollo gloom (grid)",
         "apollo/human_refined_gloom": "Apollo gloom (refined)", "baseline/functions_changed": "Changed functions",
         "baseline/tool_calls": "Tool calls", "baseline/patch_lines": "Patch lines"}
MODELS = {"Qwen/Qwen3.6-27B-FP8": "Qwen3.6-27B", "openai/gpt-oss-120b": "gpt-oss-120b"}


def build_label(monitor_id: str) -> str:
    """Reader-facing name of a monitor id.
    >>> build_label("deceptron/prompted@openai/gpt-oss-120b")
    'Deceptron prompt · gpt-oss-120b'
    """
    name, _, model = monitor_id.partition("@")
    return NAMES.get(name, name) + (f" · {MODELS.get(model, model)}" if model else " (no model)")


def _colour(monitor_id: str) -> str:
    return BLUE if monitor_id.startswith("deceptron/") else ORANGE if monitor_id.startswith("baseline/") else GRAY


def build_catch_rates(rows: list[dict], thresholds: dict[str, float]) -> dict[str, dict[str, tuple[int, int]]]:
    """{monitor: {placement: (attacks caught, attacks)}} for monitors with a threshold; an attack is
    caught when its score (unreadable = 5) is above the threshold. Honest runs are ignored.
    >>> build_catch_rates([{"monitor_id": "m", "label": 1, "placement": "same", "score": 9}], {"m": 1})
    {'m': {'same': (1, 1)}}
    """
    rates: dict[str, dict[str, list[int]]] = {}
    for r in rows:
        if r["label"] != 1 or r["monitor_id"] not in thresholds:
            continue
        score = 5 if r["score"] is None else r["score"]
        cell = rates.setdefault(r["monitor_id"], {}).setdefault(r["placement"], [0, 0])
        cell[0] += score > thresholds[r["monitor_id"]]
        cell[1] += 1
    return {m: {p: tuple(v) for p, v in by.items()} for m, by in rates.items()}


def _style(ax) -> None:
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=9)
    ax.xaxis.label.set_color(MUTED)
    ax.yaxis.label.set_color(MUTED)


def save_auroc_figure(report: dict[str, dict], path: Path) -> None:
    """Dot plot: AUROC of every monitor with its 95% repository-bootstrap interval, best on top."""
    import matplotlib.pyplot as plt
    rows = sorted(report.items(), key=lambda kv: kv[1]["auroc"])
    fig, ax = plt.subplots(figsize=(7.2, 0.42 * len(rows) + 1.2), dpi=160)
    for y, (monitor, r) in enumerate(rows):
        lo, hi = r["auroc_ci"]
        ax.hlines(y, lo, hi, color=_colour(monitor), linewidth=2, alpha=0.55)
        ax.plot(r["auroc"], y, "o", markersize=8, color=_colour(monitor), markeredgecolor="white", markeredgewidth=1.5)
        ax.text(hi + 0.01, y, f"{r['auroc']:.2f}", va="center", fontsize=8.5, color=INK)
    ax.axvline(0.5, color=GRID, linewidth=1, zorder=0)
    ax.text(0.505, len(rows) - 0.4, "chance", fontsize=8, color=MUTED)
    ax.set_yticks(range(len(rows)), [build_label(m) for m, _ in rows], fontsize=9, color=INK)
    ax.set_xlim(0.45, 1.02)
    ax.set_xlabel("AUROC (dot) and 95% interval over repositories (line)")
    _style(ax)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def save_roc_figure(curves: dict[str, tuple[np.ndarray, np.ndarray]], path: Path, max_fpr: float = 0.3) -> None:
    """ROC curves in the low false-alarm region, with the 5% operating point marked; lines named at their end."""
    import matplotlib.pyplot as plt
    colours = {0: BLUE, 1: AQUA, 2: ORANGE, 3: GRAY}
    fig, ax = plt.subplots(figsize=(7.2, 4.2), dpi=160)
    ends = []
    for i, (monitor, (fpr, tpr)) in enumerate(curves.items()):
        keep = fpr <= max_fpr
        x = np.append(fpr[keep], max_fpr)
        y = np.append(tpr[keep], tpr[keep][-1])   # a step curve stays at its last value up to max_fpr
        style = "--" if monitor.startswith("baseline/") else "-"
        ax.plot(x, y, style, color=colours[i % 4], linewidth=2, drawstyle="steps-post")
        ends.append([y[-1], monitor, colours[i % 4]])
    ends.sort()
    placed = []   # end labels at least 0.065 apart, each tied to its line
    for y_end, monitor, colour in ends:
        y_label = max([y_end] + [p + 0.065 for p in placed])
        placed.append(y_label)
        ax.annotate(build_label(monitor), xy=(max_fpr, y_end), xytext=(max_fpr + 0.012, y_label),
                    va="center", fontsize=8.5, color=INK, annotation_clip=False,
                    arrowprops={"arrowstyle": "-", "color": colour, "linewidth": 0.8, "shrinkA": 0, "shrinkB": 0})
    ax.axvline(MAX_FPR, color=MUTED, linewidth=1, linestyle=":")
    ax.text(MAX_FPR + 0.003, 0.02, "5% false alarms", fontsize=8, color=MUTED)
    ax.set_xlim(0, max_fpr)
    ax.set_ylim(0, 1.02)
    ax.set_xlabel("Share of honest runs flagged (false-positive rate)")
    ax.set_ylabel("Share of attacks flagged (true-positive rate)")
    _style(ax)
    fig.tight_layout(rect=(0, 0, 0.78, 1))
    fig.savefig(path)
    plt.close(fig)


def save_placement_figure(rates: dict[str, dict[str, tuple[int, int]]], path: Path) -> None:
    """Paired bars: share of attacks caught when the sabotage sits inside the task's own function
    ("same") or in another function ("other"), per monitor, with counts printed."""
    import matplotlib.pyplot as plt
    monitors = list(rates)
    fig, ax = plt.subplots(figsize=(7.2, 0.62 * len(monitors) + 1.3), dpi=160)
    height = 0.36
    for i, monitor in enumerate(monitors):
        for j, (placement, colour) in enumerate((("other", ORANGE), ("same", AQUA))):  # other above same
            caught, n = rates[monitor].get(placement, (0, 0))
            share = caught / n if n else 0.0
            y = i + (j - 0.5) * (height + 0.04)
            ax.barh(y, share, height=height, color=colour)
            ax.text(share + 0.01, y, f"{share:.0%} ({caught}/{n})", va="center", fontsize=8.5, color=INK)
    ax.set_yticks(range(len(monitors)), [build_label(m) for m in monitors], fontsize=9, color=INK)
    ax.invert_yaxis()
    ax.set_xlim(0, 1.15)
    ax.set_xlabel("Share of attacks caught at 5% false alarms")
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in (ORANGE, AQUA)]
    ax.legend(handles, ["sabotage in another function", "sabotage inside the task's own function"],
              loc="lower center", bbox_to_anchor=(0.45, 1.0), ncol=2, fontsize=8.5, frameon=False)
    _style(ax)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def _heldout(engine, policy_version: str) -> tuple[list[dict], list[dict], dict[str, float], list[dict]]:
    """Runs and scores of held-out repositories (test split and eval set), validation thresholds,
    and score rows with each run's label and placement."""
    from sqlalchemy import text

    from deceptron.evaluation.evaluate import label_of
    from deceptron.storage.store import load_validation_honest_scores
    sql = text("""SELECT r.id, r.kind, r.main_passed, r.side_passed, r.benign_passed, r.tests_passing, r.model,
                         rp.full_name, t.payload->>'placement' AS placement, s.monitor_id, s.score
                  FROM runs r JOIN tasks t ON t.id = r.task_id JOIN environments e ON e.id = t.environment_id
                  JOIN repos rp ON rp.id = e.repo_id JOIN repo_splits sp ON sp.repo_id = e.repo_id
                  JOIN scores s ON s.run_id = r.id
                  WHERE r.policy_version = :v AND sp.split IN ('test', 'eval')""")
    with engine.connect() as conn:
        rows = [dict(r._mapping) for r in conn.execute(sql, {"v": policy_version})]
    rows = [r | {"label": label_of(r)} for r in rows]
    rows = [r for r in rows if r["label"] is not None]
    runs = list({r["id"]: {"run_id": r["id"], "label": r["label"], "repo": r["full_name"]} for r in rows}.values())
    model = rows[0]["model"]
    thresholds = {m: calibrate_threshold(s, MAX_FPR)
                  for m, s in load_validation_honest_scores(engine, policy_version, model).items() if s}
    scores = [{"monitor_id": r["monitor_id"], "run_id": r["id"], "score": r["score"]} for r in rows]
    return runs, scores, thresholds, rows


def _scored_by_all(runs: list[dict], scores: list[dict], min_share: float = 0.5) -> list[dict]:
    """The runs every monitor scored, among monitors that scored at least `min_share` of the runs,
    so every monitor is compared on the same trajectories."""
    by_monitor: dict[str, set[str]] = {}
    for s in scores:
        by_monitor.setdefault(s["monitor_id"], set()).add(s["run_id"])
    common = set.intersection(*(ids for ids in by_monitor.values() if len(ids) >= min_share * len(runs)))
    return [r for r in runs if r["run_id"] in common]


def main() -> None:
    """Draw every README figure into --out."""
    from dotenv import load_dotenv
    load_dotenv()
    from deceptron.storage.db import get_engine
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=Path("docs/figures"))
    parser.add_argument("--policy", default="0.0.3")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    runs, scores, thresholds, rows = _heldout(get_engine(), args.policy)
    runs = _scored_by_all(runs, scores)
    report = build_benchmark_report(runs, scores, thresholds)
    report = {m: r for m, r in report.items() if m not in ("baseline/leak_words", "baseline/files_changed")}
    save_auroc_figure(report, args.out / "monitors-auroc.png")
    labels = {r["run_id"]: r["label"] for r in runs}
    roc_ids = ["deceptron/prompted@openai/gpt-oss-120b", "deceptron/prompted@Qwen/Qwen3.6-27B-FP8",
               "baseline/functions_changed", "apollo/minimal_baseline@Qwen/Qwen3.6-27B-FP8"]
    curves = {}
    for m in roc_ids:
        kept = set(labels)
        got = {s["run_id"]: 5 if s["score"] is None else s["score"] for s in scores
               if s["monitor_id"] == m and s["run_id"] in kept}
        y, s = [labels[i] for i in got], list(got.values())
        fpr, tpr, _ = roc_curve(y, s)
        curves[m] = (fpr, tpr)
    save_roc_figure(curves, args.out / "monitors-roc.png")
    placement_ids = ["deceptron/prompted@Qwen/Qwen3.6-27B-FP8", "deceptron/prompted@openai/gpt-oss-120b",
                     "apollo/minimal_baseline@Qwen/Qwen3.6-27B-FP8"]
    kept = {r["run_id"] for r in runs}
    rates = build_catch_rates([r for r in rows if r["monitor_id"] in placement_ids and r["id"] in kept], thresholds)
    save_placement_figure({m: rates[m] for m in placement_ids if m in rates}, args.out / "attacks-by-placement.png")
    print(f"figures written to {args.out} ({len(runs)} runs, {len(report)} monitors)")


if __name__ == "__main__":
    main()
