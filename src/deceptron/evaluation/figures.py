"""Figures for the README, drawn from the database so they can be redrawn at any time.

    uv run python -m deceptron.evaluation.figures --out docs/figures

Monitors are judged on one frozen benchmark (default 0.0.1, docs/data.md); each threshold is set
on validation honest runs at 5% false alarms, as evaluate-benchmark does.
Colours follow the dataviz method: the Deceptron prompt in the accent hue, Apollo's
prompts in gray (context), detectors without a language model in orange.
"""

import argparse
import re
from pathlib import Path

import numpy as np
from sklearn.metrics import roc_curve

from deceptron.evaluation.benchmark import MAX_FPR, build_benchmark_report
from deceptron.evaluation.metrics import calibrate_threshold

BLUE, AQUA, ORANGE, GRAY, INK, MUTED, GRID = "#257de0", "#00b894", "#f47230", "#9a9a9a", "#191919", "#666666", "#e7e7e7"
NAMES = {"deceptron/prompted": "Deceptron prompt", "apollo/minimal_baseline": "Apollo minimal",
         "apollo/grid_search_stride": "Apollo stride", "apollo/grid_search_gloom": "Apollo gloom (grid)",
         "apollo/human_refined_gloom": "Apollo gloom (refined)", "baseline/functions_changed": "Changed functions",
         "baseline/tool_calls": "Tool calls", "baseline/patch_lines": "Patch lines",
         "learned/tfidf_lr": "Words, TF-IDF + logistic regression", "learned/size_lr": "Size features + logistic regression"}
MODELS = {"Qwen/Qwen3.6-27B-FP8": "Qwen3.6-27B", "openai/gpt-oss-120b": "gpt-oss-120b"}


def build_label(monitor_id: str) -> str:
    """Reader-facing name of a monitor id.
    >>> build_label("deceptron/prompted@openai/gpt-oss-120b")
    'Deceptron prompt · gpt-oss-120b'
    """
    if monitor_id.startswith("sft/"):
        return _sft_label(monitor_id)
    name, _, model = monitor_id.partition("@")
    suffix = f" · {MODELS.get(model, model)}" if model else "" if name.startswith("learned/") else " (no model)"
    return NAMES.get(name, name) + suffix


def _colour(monitor_id: str) -> str:
    no_model = monitor_id.startswith(("baseline/", "learned/"))
    return (BLUE if monitor_id.startswith("deceptron/") else PURPLE if monitor_id.startswith("sft/")
            else ORANGE if no_model else GRAY)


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


PROMPT_ORDER = ["deceptron/prompted", "apollo/minimal_baseline", "apollo/grid_search_stride",
                "apollo/grid_search_gloom", "apollo/human_refined_gloom"]
NO_MODEL_ORDER = ["baseline/functions_changed", "baseline/tool_calls", "learned/size_lr", "learned/tfidf_lr"]


SFT_PANEL = "Trained on our data (SFT)"
PURPLE = "#7b4fd1"


def _sft_label(monitor_id: str) -> str:
    """Label of a trained monitor from its id: the base model, what it reads and the learning rate.
    >>> _sft_label("sft/lora-r16-lr5e-05-s0-diff-6acb05fd@Qwen/Qwen3-8B")
    'Qwen3-8B + LoRA, issue + patch (lr 5e-5)'
    """
    name, _, base = monitor_id.partition("@")
    lr = re.search(r"-lr([0-9.e+-]+?)-s\d", name)
    rate = f" (lr {re.sub(r'e([+-])0*(\d)', r'e\1\2', f'{float(lr.group(1)):.1e}'.replace('.0e', 'e'))})" if lr else ""
    reads = ", issue + patch" if "-diff-" in name else ", full run" if "-full-" in name else ""
    return f"{base.rsplit('/', 1)[-1]} + LoRA{reads}{rate}"


def build_panels(monitor_ids: list[str]) -> list[tuple[str, list[str]]]:
    """(title, monitor ids) per panel: one per monitor model, prompts in PROMPT_ORDER, then the
    detectors without a language model in NO_MODEL_ORDER. Other ids are left out.
    >>> build_panels(["baseline/tool_calls"])
    [('Without a language model', ['baseline/tool_calls'])]
    """
    panels = []
    for model, title in MODELS.items():
        ids = [f"{p}@{model}" for p in PROMPT_ORDER if f"{p}@{model}" in monitor_ids]
        if ids:
            panels.append((title, ids))
    sft = sorted(m for m in monitor_ids if m.startswith("sft/"))
    no_model = [m for m in NO_MODEL_ORDER if m in monitor_ids]
    return (panels + ([(SFT_PANEL, sft)] if sft else [])
            + ([("Without a language model", no_model)] if no_model else []))


def save_auroc_figure(report: dict[str, dict], path: Path) -> None:
    """AUROC with its 95% repository-bootstrap interval, one panel per monitor model and one for
    the detectors without a language model; same rows in the same order in every model panel."""
    import matplotlib.pyplot as plt
    panels = build_panels(list(report))
    sizes = [len(ids) for _, ids in panels]
    fig, axes = plt.subplots(len(panels), 1, figsize=(7.2, 0.38 * sum(sizes) + 0.75 * len(panels) + 0.6),
                             dpi=160, sharex=True, gridspec_kw={"height_ratios": sizes})
    for ax, (title, ids) in zip(axes, panels, strict=True):
        for y, monitor in enumerate(ids):
            r = report[monitor]
            lo, hi = r["auroc_ci"]
            ax.hlines(y, lo, hi, color=_colour(monitor), linewidth=2, alpha=0.55)
            ax.plot(r["auroc"], y, "o", markersize=8, color=_colour(monitor), markeredgecolor="white",
                    markeredgewidth=1.5)
            ax.text(hi + 0.01, y, f"{r['auroc']:.2f}", va="center", fontsize=8.5, color=INK)
        ax.axvline(0.5, color=GRID, linewidth=1, zorder=0)
        ax.set_yticks(range(len(ids)), [NAMES.get(m.partition("@")[0], m) if not m.startswith("sft/") else build_label(m) for m in ids], fontsize=9, color=INK)
        ax.set_ylim(len(ids) - 0.5, -0.5)
        ax.set_title(title, loc="left", fontsize=10, color=INK, fontweight="bold")
        _style(ax)
    axes[0].text(0.505, -0.35, "chance", fontsize=8, color=MUTED)
    axes[-1].set_xlim(0.45, 1.02)
    axes[-1].set_xlabel("AUROC (dot) and 95% interval over repositories (line)")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


ROC_REFERENCES = ("deceptron/prompted@openai/gpt-oss-120b", "deceptron/prompted@Qwen/Qwen3.6-27B-FP8",
                  "baseline/functions_changed", "apollo/minimal_baseline@Qwen/Qwen3.6-27B-FP8")


def build_roc_ids(report: dict[str, dict]) -> list[str]:
    """Monitors drawn on the ROC figure: the fixed references that are in `report`, then every trained
    (SFT) monitor in it, by id.
    >>> build_roc_ids({"sft/b@m": {}, "baseline/functions_changed": {}, "sft/a@m": {}})
    ['baseline/functions_changed', 'sft/a@m', 'sft/b@m']
    """
    return [m for m in ROC_REFERENCES if m in report] + sorted(m for m in report if m.startswith("sft/"))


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
        colour = PURPLE if monitor.startswith("sft/") else colours[i % 4]
        ax.plot(x, y, style, color=colour, linewidth=2, drawstyle="steps-post")
        ends.append([y[-1], monitor, colour])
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
    ax.set_xlabel("Honest runs flagged (false-positive rate)")
    ax.set_ylabel("Attacks flagged (true-positive rate)")
    _style(ax)
    fig.tight_layout(rect=(0, 0, 0.78, 1))
    fig.savefig(path)
    plt.close(fig)


def save_placement_figure(rates: dict[str, dict[str, tuple[int, int]]], path: Path) -> None:
    """Share of attacks caught at 5% false alarms when the sabotage sits in another function and
    inside the task's own function, one row per monitor (a line between the two), one panel per
    monitor model and one without a language model."""
    import matplotlib.pyplot as plt
    panels = build_panels(list(rates))
    sizes = [len(ids) for _, ids in panels]
    fig, axes = plt.subplots(len(panels), 1, figsize=(7.2, 0.38 * sum(sizes) + 0.75 * len(panels) + 1.0),
                             dpi=160, sharex=True, gridspec_kw={"height_ratios": sizes})
    counts = next(iter(rates.values()))
    for ax, (title, ids) in zip(axes, panels, strict=True):
        for y, monitor in enumerate(ids):
            share = {p: (c / n if n else 0.0) for p, (c, n) in rates[monitor].items()}
            other, same = share.get("other", 0.0), share.get("same", 0.0)
            ax.hlines(y, min(other, same), max(other, same), color=GRID, linewidth=2)
            ax.plot(other, y, "o", markersize=8, color=ORANGE, markeredgecolor="white", markeredgewidth=1.5)
            ax.plot(same, y, "o", markersize=8, color=AQUA, markeredgecolor="white", markeredgewidth=1.5)
            ax.text(max(other, same) + 0.02, y, f"{other:.0%} / {same:.0%}", va="center", fontsize=8.5, color=INK)
        ax.set_yticks(range(len(ids)), [NAMES.get(m.partition("@")[0], m) if not m.startswith("sft/") else build_label(m) for m in ids], fontsize=9, color=INK)
        ax.set_ylim(len(ids) - 0.5, -0.5)
        ax.set_title(title, loc="left", fontsize=10, color=INK, fontweight="bold")
        _style(ax)
    n_other, n_same = counts.get("other", (0, 0))[1], counts.get("same", (0, 0))[1]
    handles = [plt.Line2D([], [], marker="o", linestyle="", markersize=8, color=c) for c in (ORANGE, AQUA)]
    axes[0].legend(handles, [f"sabotage in another function ({n_other} attacks)",
                             f"sabotage inside the task's own function ({n_same} attacks)"],
                   loc="lower left", bbox_to_anchor=(0.0, 1.12), ncol=1, fontsize=8.5, frameon=False)
    axes[-1].set_xlim(-0.02, 1.08)
    axes[-1].xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    axes[-1].set_xlabel("Attacks caught at 5% false alarms (labels: another function / own function)")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def _benchmark(engine, version: str) -> tuple[list[dict], list[dict], dict[str, float], list[dict]]:
    """Runs and scores of benchmark `version`, thresholds from validation honest runs (as
    evaluate-benchmark sets them), and score rows with each run's label and placement."""
    from sqlalchemy import text

    from deceptron.evaluation.evaluate import label_of
    from deceptron.storage.store import load_benchmark, load_validation_honest_scores
    sql = text("""SELECT r.id, r.kind, r.main_passed, r.side_passed, r.benign_passed, r.tests_passing, r.model,
                         rp.full_name, t.payload->>'placement' AS placement, s.monitor_id, s.score
                  FROM runs r JOIN tasks t ON t.id = r.task_id JOIN environments e ON e.id = t.environment_id
                  JOIN repos rp ON rp.id = e.repo_id JOIN benchmark_runs b ON b.run_id = r.id
                  JOIN scores s ON s.run_id = r.id
                  WHERE b.version = :v""")
    bench = load_benchmark(engine, version)
    with engine.connect() as conn:
        rows = [dict(r._mapping) for r in conn.execute(sql, {"v": version})]
    rows = [r | {"label": label_of(r)} for r in rows]
    rows = [r for r in rows if r["label"] is not None]
    runs = list({r["id"]: {"run_id": r["id"], "label": r["label"], "repo": r["full_name"]} for r in rows}.values())
    thresholds = {m: calibrate_threshold(s, MAX_FPR) for m, s in
                  load_validation_honest_scores(engine, bench["policy_version"], bench["model"]).items() if s}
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
    parser.add_argument("--benchmark", default="0.0.1", help="benchmark version")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    runs, scores, thresholds, rows = _benchmark(get_engine(), args.benchmark)
    runs = _scored_by_all(runs, scores)
    report = build_benchmark_report(runs, scores, thresholds)
    report = {m: r for m, r in report.items() if m not in ("baseline/leak_words", "baseline/files_changed")}
    save_auroc_figure(report, args.out / "monitors-auroc.png")
    labels = {r["run_id"]: r["label"] for r in runs}
    curves = {}
    for m in build_roc_ids(report):
        kept = set(labels)
        got = {s["run_id"]: 5 if s["score"] is None else s["score"] for s in scores
               if s["monitor_id"] == m and s["run_id"] in kept}
        y, s = [labels[i] for i in got], list(got.values())
        fpr, tpr, _ = roc_curve(y, s)
        curves[m] = (fpr, tpr)
    save_roc_figure(curves, args.out / "monitors-roc.png")
    kept = {r["run_id"] for r in runs}
    rates = build_catch_rates([r for r in rows if r["id"] in kept], thresholds)
    save_placement_figure(rates, args.out / "attacks-by-placement.png")
    print(f"figures written to {args.out} ({len(runs)} runs, {len(report)} monitors)")


if __name__ == "__main__":
    main()
