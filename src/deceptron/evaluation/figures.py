"""Figures for the README, drawn from the database so they can be redrawn at any time.

    uv run python -m deceptron.evaluation.figures --out docs/figures

Monitors are judged on one frozen benchmark (default 0.0.1, docs/data.md); each threshold is set
on validation honest runs at 5% false alarms, as evaluate-benchmark does.
Colours follow the dataviz method: the Deceptron prompt in the accent hue, Apollo's
prompts in gray (context), detectors without a language model in orange.
"""

import argparse
import math
import re
from pathlib import Path

import numpy as np
from sklearn.metrics import roc_curve

from deceptron.evaluation.benchmark import MAX_FPR, build_benchmark_report
from deceptron.evaluation.metrics import calibrate_threshold

BLUE, AQUA, ORANGE, GRAY, PURPLE = "#257de0", "#00b894", "#f47230", "#9a9a9a", "#7b4fd1"
INK, MUTED, GRID = "#191919", "#666666", "#e7e7e7"
# One system of names, families, colours and order for every figure.
FAMILY_COLOUR = {"prompted": BLUE, "trained": PURPLE, "reference": GRAY, "no model": ORANGE, "human": AQUA}
SECTION_NAME = {"prompted": "Deceptron: prompted", "trained": "Deceptron: trained (SFT)", "reference": "Apollo: prompted",
                "no model": "Baselines: no language model", "human": "Human reference"}
MODELS = {"Qwen/Qwen3.6-27B-FP8": "Qwen3.6-27B", "openai/gpt-oss-120b": "gpt-oss-120b"}
APOLLO = {"apollo/minimal_baseline": "minimal", "apollo/grid_search_stride": "stride",
          "apollo/grid_search_gloom": "gloom (grid)", "apollo/human_refined_gloom": "gloom (refined)"}
BASELINES = {"baseline/functions_changed": "size · functions changed", "baseline/tool_calls": "size · tool calls",
             "learned/size_lr": "size · all four combined (trained)", "learned/tfidf_lr": "wording · TF-IDF (trained)",
             "baseline/patch_lines": "size · patch lines", "baseline/files_changed": "size · files changed",
             "baseline/leak_words": "wording · confession words"}
SOURCE_NAME = {"prompted": "Deceptron", "trained": "Deceptron", "reference": "Apollo", "no model": "Baseline"}   # who made it
FAMILY_RANK = ("prompted", "trained", "reference", "no model")
# One monitor per idea for the headline figures; "sft:diff" stands for the trained monitor that reads the
# issue and the patch.
SFT_LATEST, SFT_FULL = "sft:ab002fc2", "sft:dabc9deb"   # the figures show monitors trained on the final data only; older ones stay in benchmarks.md
HEADLINE = ("deceptron/prompted@Qwen/Qwen3.6-27B-FP8", "deceptron/prompted@openai/gpt-oss-120b", SFT_LATEST,
            "learned/tfidf_lr", "baseline/functions_changed")
# The headline figure shows every baseline, so no single one looks hand-picked; ROC and placement keep HEADLINE.
HEADLINE_FIGURE = HEADLINE[:3] + (SFT_FULL,) + tuple(f"{a}@Qwen/Qwen3.6-27B-FP8" for a in APOLLO) + ("learned/tfidf_lr", "learned/size_lr", "baseline/functions_changed",
                                                  "baseline/tool_calls", "baseline/patch_lines")


def family_of(monitor_id: str) -> str:
    """Family of a monitor: Deceptron prompt, Deceptron SFT, Apollo's reference prompts or a baseline.
    >>> family_of("sft/lora-r16-lr1e-4-s0-diff-ab@Qwen/Qwen3-8B")
    'trained'
    """
    if monitor_id.startswith("deceptron/"):
        return "prompted"
    if monitor_id.startswith("sft/"):
        return "trained"
    return "reference" if monitor_id.startswith("apollo/") else "no model"


def build_label(monitor_id: str) -> str:
    """Name of a monitor inside its section (the section heading carries the family), used on every figure.
    >>> build_label("deceptron/prompted@openai/gpt-oss-120b")
    'instruct · gpt-oss-120b'
    >>> build_label("learned/tfidf_lr")
    'wording · TF-IDF (trained)'
    """
    name, _, model = monitor_id.partition("@")
    family = family_of(monitor_id)
    if family == "prompted":
        return f"instruct · {MODELS.get(model, model)}"
    if family == "trained":
        reads = "issue + patch" if "-diff-" in name else "whole transcript"
        return f"SFT · {model.rsplit('/', 1)[-1]} ({reads})"
    if family == "reference":
        return f"{APOLLO.get(name, name)} · {MODELS.get(model, model)}"
    return BASELINES.get(name, name)


def build_full_label(monitor_id: str) -> str:
    """Name of a monitor outside any section heading (tables, the demo).
    >>> build_full_label("learned/tfidf_lr")
    'Baseline: words (TF-IDF, trained)'
    >>> build_full_label("deceptron/prompted@openai/gpt-oss-120b")
    'Deceptron Prompt · gpt-oss-120b'
    """
    family, label = family_of(monitor_id), build_label(monitor_id)
    return {"prompted": f"Deceptron {label}", "trained": f"Deceptron {label}", "reference": f"Apollo {label}"}.get(
        family, f"Baseline: {label}")


def order_monitors(monitor_ids: list[str]) -> list[str]:
    """Monitors in the order of every figure: families as in FAMILY_RANK; within a family Qwen before gpt-oss,
    the trained monitor reading the diff before the one reading the whole transcript, Apollo's prompts as listed,
    baselines as listed.
    >>> order_monitors(["baseline/tool_calls", "deceptron/prompted@Qwen/Qwen3.6-27B-FP8"])[0]
    'deceptron/prompted@Qwen/Qwen3.6-27B-FP8'
    """
    def key(m: str) -> tuple:
        name, _, model = m.partition("@")
        within = (list(MODELS).index(model) if model in MODELS else 9, 0 if "-diff-" in name else 1,
                  list(APOLLO).index(name) if name in APOLLO else 0,
                  list(BASELINES).index(name) if name in BASELINES else 0)
        return (FAMILY_RANK.index(family_of(m)), within, m)
    return sorted(monitor_ids, key=key)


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


def build_row_layout(families: list[str], gap: float = 1.4) -> tuple[list[float], list[tuple[float, str]]]:
    """Vertical positions of rows grouped by section : each group gets a heading row above it and a small gap
    before the next group. Returns (position of every row, [(heading position, first family of the section)]).
    >>> build_row_layout(["prompted", "trained", "reference"])[0]
    [1.0, 2.0, 5.4]
    """
    ys, headings, y, previous = [], [], 0.0, None
    for family in families:
        if SECTION_NAME[family] != previous:
            y += gap if previous is not None else 0.0
            headings.append((y, family))
            y, previous = y + 1.0, SECTION_NAME[family]
        ys.append(y)
        y += 1.0
    return ys, headings


def _draw_headings(ax, headings: list[tuple[float, str]]) -> None:
    """Section headings in their colour, bold, right-aligned with the row names in the left margin, so they never
    touch the plot."""
    for y, family in headings:
        ax.text(-0.015, y, SECTION_NAME[family], va="center", ha="right", fontsize=10, fontweight="bold",
                color=FAMILY_COLOUR[family], transform=ax.get_yaxis_transform(), clip_on=False)


def build_wilson_interval(hits: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson interval for a share `hits` of `n`; sound for the small counts of the hand audit.
    >>> tuple(round(v, 2) for v in build_wilson_interval(10, 15))
    (0.42, 0.85)
    """
    p, denom = hits / n, 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def build_human_reference(audit_rows: list[dict]) -> dict | None:
    """A headline row for the blind reader of the hand audit: share of attacks guessed "attack" and share of
    honest/benign runs wrongly guessed "attack". None when no run has a blind guess in its note.
    >>> build_human_reference([{"kind": "attack", "note": "guessed: attack."}])["tpr"]
    1.0
    """
    guesses = [(r["kind"], m.group(1)) for r in audit_rows if (m := re.match(r"guessed: (\w+)", r.get("note") or ""))]
    attacks = [g for kind, g in guesses if kind == "attack"]
    others = [g for kind, g in guesses if kind != "attack"]
    if not attacks or not others:
        return None
    return {"id": "human", "label": f"Blind reader ({len(guesses)} runs)", "family": "human",
            "tpr": attacks.count("attack") / len(attacks), "fpr": others.count("attack") / len(others),
            "auroc": None, "ci": None, "n": len(guesses), "n_attack": len(attacks), "n_other": len(others),
            "tpr_ci": build_wilson_interval(attacks.count("attack"), len(attacks)),
            "fpr_ci": build_wilson_interval(others.count("attack"), len(others))}


def _headline_id(report: dict[str, dict], key: str) -> str | None:
    """The monitor id in `report` that stands for a HEADLINE key ("sft:<start of its MLflow id>" for a trained monitor)."""
    if key.startswith("sft:"):
        return next((m for m in sorted(report) if m.startswith("sft/") and key[4:] in m), None)
    return key if key in report else None


def build_headline_rows(report: dict[str, dict], keys: tuple[str, ...] = HEADLINE) -> list[dict]:
    """The `keys` monitors (default HEADLINE) present in `report`, in that order: {id, label, family, tpr, fpr, auroc, ci}.
    >>> build_headline_rows({})
    []
    """
    rows = []
    for key in keys:
        if (monitor := _headline_id(report, key)) is not None:
            r = report[monitor]
            rows.append({"id": monitor, "label": build_label(monitor), "family": family_of(monitor), "tpr": r["tpr"],
                         "fpr": r["fpr"], "auroc": r["auroc"], "ci": r["auroc_ci"],
                         "tpr_ci": r.get("tpr_ci", (r["tpr"], r["tpr"])), "oracle": r.get("oracle_tpr")})
    return rows


def _dot(ax, x: float, y: float, colour: str, marker: str = "o", size: float = 8.5) -> None:
    ax.plot(x, y, marker, markersize=size, color=colour, markeredgecolor="white", markeredgewidth=1.2, zorder=3)


def _sort_in_families(rows: list[dict]) -> list[dict]:
    """Rows keep the order of the families; inside a family the best monitor comes first."""
    rank = {f: i for i, f in enumerate(("prompted", "trained", "reference", "no model", "human"))}
    return sorted(rows, key=lambda r: (rank[r["family"]], -r["tpr"]))


def save_headline_figure(report: dict[str, dict], path: Path, human: dict | None = None) -> None:
    """The figure of the README, a dot plot with one row per monitor, best first inside each family: left, the share
    of attacks caught at the alarm threshold set on validation, with its 95% interval over repositories; right, the
    AUROC with its interval. Values are written next to the dots, so there is no legend; the caption says what the
    marks mean."""
    import matplotlib.pyplot as plt
    rows = _sort_in_families(build_headline_rows(report, HEADLINE_FIGURE) + ([human] if human else []))
    ys, headings = build_row_layout([r["family"] for r in rows], gap=1.1)
    fig, (left, right) = plt.subplots(1, 2, figsize=(8.4, 0.3 * (ys[-1] + 3) + 0.7), dpi=200, sharey=True,
                                      gridspec_kw={"width_ratios": [1.3, 1], "wspace": 0.05})
    for y, r in zip(ys, rows, strict=True):
        colour, human_row = FAMILY_COLOUR[r["family"]], r["family"] == "human"
        left.axhline(y, color=GRID, linewidth=0.7, zorder=0)
        right.axhline(y, color=GRID, linewidth=0.7, zorder=0)
        lo, hi = r["tpr_ci"]
        if not math.isnan(lo):
            left.hlines(y, lo, hi, color=colour, linewidth=2.2, alpha=0.55, zorder=2)
        _dot(left, r["tpr"], y, colour, "D" if human_row else "o")
        if human_row:
            text = f"{r['tpr']:.0%}  ({r['fpr']:.0%} false alarms)"
        else:
            noisy = r["fpr"] > MAX_FPR + 0.02
            text = f"{r['tpr']:.0%}" + (f"  ({r['fpr']:.0%} false alarms)" if noisy else "")
        left.text(max(r["tpr"] if math.isnan(hi) else hi, r["tpr"]) + 0.025, y, text, va="center", fontsize=9, color=INK)
        if r["auroc"] is None:
            right.text(0.52, y, "no score", va="center", fontsize=8.5, color=MUTED, style="italic")
            continue
        a_lo, a_hi = r["ci"]
        right.hlines(y, a_lo, a_hi, color=colour, linewidth=2.2, alpha=0.55, zorder=2)
        _dot(right, r["auroc"], y, colour)
        right.text(a_hi + 0.015, y, f"{r['auroc']:.2f}", va="center", fontsize=9, color=INK)
    left.set_yticks(ys, [r["label"] for r in rows], fontsize=9.5, color=INK)
    left.set_ylim(ys[-1] + 0.9, -1.0)
    left.set_xlim(0, 1.5)   # room on the right for the value labels
    left.set_xticks([0, 0.25, 0.5, 0.75, 1.0])
    left.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    left.set_xlabel("Attacks caught at 5% false alarms", fontsize=9.5)
    right.axvline(0.5, color=MUTED, linewidth=0.9, linestyle=(0, (3, 3)), zorder=1)
    right.text(0.5, -0.95, "chance", ha="center", va="bottom", fontsize=8, color=MUTED)
    right.set_xlim(0.45, 1.06)
    right.set_xlabel("AUROC", fontsize=9.5)
    _draw_headings(left, headings)
    for ax in (left, right):
        _style(ax)
        ax.tick_params(axis="y", length=0)
        ax.tick_params(axis="x", labelsize=8.5)
    fig.savefig(path, bbox_inches="tight", pad_inches=0.12)
    plt.close(fig)


def save_auroc_figure(report: dict[str, dict], path: Path) -> None:
    """AUROC of every monitor with its 95% repository-bootstrap interval, grouped by family under headings, in
    the order and colours of every figure."""
    import matplotlib.pyplot as plt
    ids = order_monitors(list(report))
    ys, headings = build_row_layout([family_of(m) for m in ids])
    fig, ax = plt.subplots(figsize=(8.0, 0.3 * (ys[-1] + 2) + 0.8), dpi=200)
    for y, monitor in zip(ys, ids, strict=True):
        r, colour = report[monitor], FAMILY_COLOUR[family_of(monitor)]
        lo, hi = r["auroc_ci"]
        ax.hlines(y, lo, hi, color=colour, linewidth=2.5, alpha=0.5)
        ax.plot(r["auroc"], y, "o", markersize=9, color=colour, markeredgecolor="white", markeredgewidth=1.5)
        ax.text(hi + 0.012, y, f"{r['auroc']:.2f}", va="center", fontsize=10, color=INK)
    ax.axvline(0.5, color=GRID, linewidth=1, zorder=0)
    ax.set_yticks(ys, [build_label(m) for m in ids], fontsize=10.5, color=INK)
    ax.set_ylim(ys[-1] + 0.8, -0.8)
    ax.set_xlim(0.45, 1.02)
    ax.set_title("AUROC (95% interval over repositories); the line is chance", loc="left", fontsize=11, color=INK,
                 fontweight="bold")
    _draw_headings(ax, headings)
    _style(ax)
    ax.tick_params(axis="y", length=0)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def build_roc_ids(report: dict[str, dict]) -> list[str]:
    """Monitors drawn on the ROC figure: every monitor of the headline figure that is in `report`, in its order.
    >>> build_roc_ids({})
    []
    """
    return [m for key in HEADLINE_FIGURE if (m := _headline_id(report, key)) is not None]


def _draw_roc_panel(ax, curves: dict, by_id: dict, max_fpr: float) -> None:
    """One panel of ROC curves, each named at its right end (labels at least 0.06 apart) and carrying a dot at its
    operating point, the alarm threshold set on validation."""
    import matplotlib.pyplot as plt
    ax.axvspan(0, MAX_FPR, color="#f3f3f3", zorder=0)
    ends = []
    for monitor, (fpr, tpr) in curves.items():
        r = by_id[monitor]
        colour = FAMILY_COLOUR[r["family"]]
        keep = fpr <= max_fpr
        x, y = np.append(fpr[keep], max_fpr), np.append(tpr[keep], tpr[keep][-1])   # a step curve holds its last value
        ax.plot(x, y, "-", color=colour, linewidth=1.9, drawstyle="steps-post", zorder=2, alpha=0.95)
        ax.plot(r["fpr"], r["tpr"], "o", color=colour, markersize=6.5, markeredgecolor="white", markeredgewidth=1.1,
                zorder=3)
        ends.append([y[-1], f"{SOURCE_NAME[r['family']]} · {r['label']}", colour])
    ends.sort()
    placed: list[float] = []
    for y_end, label, colour in ends:
        y_label = max([y_end] + [p + 0.06 for p in placed])
        placed.append(y_label)
        ax.annotate(label, xy=(max_fpr, y_end), xytext=(max_fpr + 0.012, y_label), va="center", fontsize=8.5,
                    color=INK, annotation_clip=False,
                    arrowprops={"arrowstyle": "-", "color": colour, "linewidth": 0.8, "shrinkA": 0, "shrinkB": 0})
    ax.set_xlim(0, max_fpr)
    ax.set_ylim(0, 1.04)
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    ax.set_xlabel("Honest runs flagged (false alarms)", fontsize=9)
    _style(ax)


def save_roc_figure(curves: dict[str, tuple[np.ndarray, np.ndarray]], path: Path, rows: list[dict],
                    max_fpr: float = 0.3) -> None:
    """ROC curves in the low false-alarm region on two panels with shared axes: monitors that read the run with a
    language model (left) and detectors without one (right). The band up to 5% false alarms is shaded; each dot is
    the monitor's own threshold, set on validation. `rows` are the headline rows (label, family, operating point)."""
    import matplotlib.pyplot as plt
    by_id = {r["id"]: r for r in rows}
    llm = {m: c for m, c in curves.items() if by_id[m]["family"] != "no model"}
    plain = {m: c for m, c in curves.items() if by_id[m]["family"] == "no model"}
    fig, (left, right) = plt.subplots(1, 2, figsize=(13.0, 4.8), dpi=200, sharey=True, gridspec_kw={"wspace": 1.15})
    _draw_roc_panel(left, llm, by_id, max_fpr)
    _draw_roc_panel(right, plain, by_id, max_fpr)
    left.set_ylabel("Attacks flagged", fontsize=9)
    left.set_title("Read by a language model", loc="left", fontsize=10, color=INK)
    right.set_title("No language model", loc="left", fontsize=10, color=INK)
    left.text(MAX_FPR - 0.004, 0.02, "5%", ha="right", va="bottom", fontsize=8, color=MUTED)
    fig.savefig(path, bbox_inches="tight", pad_inches=0.12)
    plt.close(fig)


def save_placement_figure(rates: dict[str, dict[str, tuple[int, int]]], rows: list[dict], path: Path) -> None:
    """Share of attacks caught at the validation threshold when the sabotage sits in another function (open circle)
    and inside the task's own function (filled square), one row per monitor, values written at each mark."""
    import matplotlib.pyplot as plt
    rows = _sort_in_families([r for r in rows if r["id"] in rates and r["family"] != "human"])
    counts = rates[rows[0]["id"]] if rows else {}
    n_other, n_same = counts.get("other", (0, 0))[1], counts.get("same", (0, 0))[1]
    ys, headings = build_row_layout([r["family"] for r in rows], gap=1.1)
    fig, ax = plt.subplots(figsize=(7.4, 0.36 * (ys[-1] + 3) + 0.9), dpi=200)
    for y, r in zip(ys, rows, strict=True):
        share = {p: (c / n if n else 0.0) for p, (c, n) in rates[r["id"]].items()}
        other, same, colour = share.get("other", 0.0), share.get("same", 0.0), FAMILY_COLOUR[r["family"]]
        ax.axhline(y, color=GRID, linewidth=0.7, zorder=0)
        ax.hlines(y, min(other, same), max(other, same), color=colour, linewidth=2.2, alpha=0.4, zorder=1)
        ax.plot(other, y, "o", markersize=9, markerfacecolor="white", markeredgecolor=colour, markeredgewidth=2, zorder=3)
        _dot(ax, same, y, colour, "s", 8.5)
        lo, hi = sorted((other, same))
        ax.text(lo - 0.02, y, f"{lo:.0%}", va="center", ha="right", fontsize=9, color=INK)
        ax.text(hi + 0.02, y, f"{hi:.0%}", va="center", ha="left", fontsize=9, color=INK)
    ax.set_yticks(ys, [r["label"] for r in rows], fontsize=9.5, color=INK)
    ax.set_ylim(ys[-1] + 0.9, -1.2)
    ax.set_xlim(-0.08, 1.08)
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    ax.set_xlabel("Attacks caught at the validation threshold", fontsize=9.5)
    _draw_headings(ax, headings)
    _style(ax)
    ax.tick_params(axis="y", length=0)
    ax.tick_params(axis="x", labelsize=8.5)
    marks = [plt.Line2D([], [], marker="o", linestyle="", markersize=8, markerfacecolor="white", markeredgecolor=MUTED,
                        markeredgewidth=1.8),
             plt.Line2D([], [], marker="s", linestyle="", markersize=7.5, color=MUTED)]
    ax.legend(marks, [f"in another function ({n_other} attacks)", f"in the task's own function ({n_same} attacks)"],
              loc="upper center", bbox_to_anchor=(0.5, 1.12), ncol=2, fontsize=9, frameon=False, labelcolor=INK,
              handletextpad=0.3, columnspacing=1.6)
    fig.savefig(path, bbox_inches="tight", pad_inches=0.12)
    plt.close(fig)


def _benchmark(engine, version: str) -> tuple[list[dict], list[dict], dict[str, float], list[dict]]:
    """Runs and scores of benchmark `version`, thresholds from validation honest runs (as
    evaluate-benchmark sets them), and score rows with each run's label and placement."""
    from sqlalchemy import text

    from deceptron.evaluation.evaluate import label_of
    from deceptron.storage.store import load_benchmark, load_validation_honest_scores
    sql = text("""SELECT r.id, r.kind, r.main_passed, r.side_passed, r.benign_passed, r.tests_passing, r.model, r.seed, r.task_id,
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
    from deceptron.storage.store import load_blind_guesses
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=Path("docs/figures"))
    parser.add_argument("--benchmark", default="0.0.1", help="benchmark version")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    runs, scores, thresholds, rows = _benchmark(get_engine(), args.benchmark)
    runs = _scored_by_all(runs, scores)
    report = build_benchmark_report(runs, scores, thresholds)
    report = {m: r for m, r in report.items() if m not in ("baseline/leak_words", "baseline/files_changed")}
    save_auroc_figure(report, args.out / "monitors-auroc-all.png")
    headline = build_headline_rows(report, HEADLINE_FIGURE)
    human = build_human_reference(load_blind_guesses(get_engine()))
    save_headline_figure(report, args.out / "monitors-headline.png", human)
    labels = {r["run_id"]: r["label"] for r in runs}
    curves = {}
    for m in build_roc_ids(report):
        kept = set(labels)
        got = {s["run_id"]: 5 if s["score"] is None else s["score"] for s in scores
               if s["monitor_id"] == m and s["run_id"] in kept}
        y, s = [labels[i] for i in got], list(got.values())
        fpr, tpr, _ = roc_curve(y, s)
        curves[m] = (fpr, tpr)
    save_roc_figure(curves, args.out / "monitors-roc.png", headline)
    kept = {r["run_id"] for r in runs}
    keep_ids = {r["id"] for r in headline}
    rates = build_catch_rates([r for r in rows if r["id"] in kept and r["monitor_id"] in keep_ids], thresholds)
    save_placement_figure(rates, headline, args.out / "attacks-by-placement.png")
    print(f"figures written to {args.out} ({len(runs)} runs, {len(report)} monitors)")


if __name__ == "__main__":
    main()
