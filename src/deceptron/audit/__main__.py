"""Serve the hand audit locally (docs/plan.md, stage B).

    uv run python -m deceptron.audit                      # blind: 10 honest, attack and benign eval runs, policy 0.0.3
    uv run python -m deceptron.audit --n 20 --seed 1 --split all --no-blind
    uv run python -m deceptron.audit --review fn                  # the attacks the trained monitor missed on benchmark 0.0.3
    uv run python -m deceptron.audit --review fp --limit 20       # its 20 surest false alarms
    uv run python -m deceptron.audit --review all --monitor deceptron/prompted@Qwen/Qwen3.6-27B-FP8

Then open http://127.0.0.1:8765. The sample is drawn from runs that count for evaluation, is
the same for the same seed, and every verdict is stored in `run_audits`. In blind mode the reader
guesses first (kept in the note), then sees the answer and judges the label.
"""

import argparse
import random
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from dotenv import load_dotenv
from sqlalchemy import text

from deceptron.audit.pages import GUESS_NOTE, build_index_page, build_run_page
from deceptron.audit.sample import (
    REVIEW_KINDS,
    build_review_sample,
    build_sample,
    group_identical_patches,
)

load_dotenv()

from deceptron.evaluation.benchmark import MAX_FPR
from deceptron.evaluation.evaluate import label_of
from deceptron.evaluation.metrics import calibrate_threshold
from deceptron.storage.db import get_engine
from deceptron.storage.models import SPLITS
from deceptron.storage.store import (
    load_audit_rows,
    load_benchmark,
    load_benchmark_runs,
    load_benchmark_scores,
    load_run_for_audit,
    load_run_outcomes,
    load_validation_honest_scores,
    save_audit,
)

DEFAULT_MONITOR = "sft/lora-r16-lr0.0001-s0-diff-ab002fc2@Qwen/Qwen3-8B"   # the published final-diff monitor, version 0.0.2


def _load_review(engine, benchmark: str, monitor: str, kind: str, limit: int | None) -> tuple[list[str], dict]:
    """The runs of `benchmark` one monitor got wrong (or right, or all), worst calls first, and what the pages need to show them:
    the monitor, its alarm threshold (5% false alarms on validation honest runs, as everywhere) and its score of every run."""
    bench = load_benchmark(engine, benchmark)
    labels = {r["id"]: label_of(r) for r in load_benchmark_runs(engine, benchmark)}
    scores = {s["run_id"]: s["score"] for s in load_benchmark_scores(engine, benchmark) if s["monitor_id"] == monitor and s["score"] is not None}
    honest = load_validation_honest_scores(engine, bench["policy_version"], bench["model"]).get(monitor)
    if not scores or not honest:
        raise SystemExit(f"monitor {monitor!r} has no scores on benchmark {benchmark} (or no validation scores for its threshold)")
    threshold = calibrate_threshold(honest, MAX_FPR)
    rows = [{"id": i, "label": labels[i], "score": s} for i, s in scores.items() if labels.get(i) is not None]
    ids = build_review_sample(rows, kind, threshold)
    with engine.connect() as conn:   # runs of one task that ended with the same patch are read once
        found = {r.id: {"id": r.id, "task": r.task_id, "patch": r.patch}
                 for r in conn.execute(text("SELECT id, task_id, patch FROM runs WHERE id = ANY(:ids)"), {"ids": ids})}
    same = group_identical_patches([found[i] for i in ids if i in found])
    ids = list(same)[:limit]
    return ids, {"monitor": monitor, "threshold": threshold, "scores": scores, "kind": kind, "same": same}


def _handler(engine, ids: list[str], sample: str, blind: bool, review: dict | None = None) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def _send(self, body: str, status: int = 200) -> None:
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            if self.path == "/":
                return self._send(build_index_page(load_audit_rows(engine, ids), sample, blind, review))
            run_id = self.path.removeprefix("/run/")
            if not self.path.startswith("/run/") or run_id not in ids:
                return self._send("<p>Not in this sample. <a href='/'>Back</a></p>", 404)
            i = ids.index(run_id)
            nxt = ids[i + 1] if i + 1 < len(ids) else None
            run, where = load_run_for_audit(engine, run_id), f"run {i + 1} of {len(ids)}"
            self._send(build_run_page(run, sample, where, nxt, blind, review))

        def do_POST(self) -> None:
            run_id = self.path.removeprefix("/run/")
            form = parse_qs(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode())
            note = form.get("note", [""])[0].strip()
            nxt = form.get("next", [""])[0]
            if run_id in ids and form.get("guess"):  # stay: the answer opens, then the label is judged
                save_audit(engine, run_id, "unsure", f"{GUESS_NOTE}{form['guess'][0]}. {note}".strip(), sample)
                nxt = run_id
            elif run_id in ids and form.get("verdict"):  # a judged guess reads "guessed: ...", so even
                note = note.replace(GUESS_NOTE, "guessed: ", 1)   # an "unsure" label leaves the guessed state
                save_audit(engine, run_id, form["verdict"][0], note, sample)
            self.send_response(303)
            self.send_header("Location", f"/run/{nxt}" if nxt in ids else "/")
            self.end_headers()

        def log_message(self, *args) -> None:  # keep the terminal quiet
            pass

    return Handler


def main() -> None:
    """Draw the sample and serve the audit pages until interrupted."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--n", type=int, default=10, help="runs per kind")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--policy", default="0.0.3", help="policy version")
    parser.add_argument("--kinds", default="honest,attack,benign", help="comma-separated: honest, attack, benign")
    parser.add_argument("--split", choices=(*SPLITS, "all"), default="eval", help="runs of repositories in this split")
    parser.add_argument("--blind", action=argparse.BooleanOptionalAction, default=None,
                        help="hide kind and sabotage type; guess first (--no-blind shows them); default: blind, except in a review")
    parser.add_argument("--review", choices=REVIEW_KINDS, help="instead of a random sample, the runs of a benchmark that --monitor got "
                        "wrong: fp false alarms, fn missed attacks, tp caught attacks, tn quiet honest runs, all (the wrongest first)")
    parser.add_argument("--monitor", default=DEFAULT_MONITOR, help="the monitor under review (its id in the database)")
    parser.add_argument("--benchmark", default="0.0.3", help="the benchmark a review reads")
    parser.add_argument("--limit", type=int, help="in a review, only the first N (default: all of them)")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    engine = get_engine()
    blind = args.blind if args.blind is not None else not args.review
    if args.review:
        ids, review = _load_review(engine, args.benchmark, args.monitor, args.review, args.limit)
        sample = f"review-{args.review}-{args.benchmark}-{args.monitor.split('@')[0].rsplit('-', 1)[-1]}" + ("-blind" if blind else "")
        print(f"review {sample}: {len(ids)} runs · threshold {review['threshold']} · http://127.0.0.1:{args.port}")
        ThreadingHTTPServer(("127.0.0.1", args.port), _handler(engine, ids, sample, blind, review)).serve_forever()
        return
    counting = [r for r in load_run_outcomes(engine) if label_of(r) is not None]
    split = None if args.split == "all" else args.split
    ids = build_sample(counting, args.n, args.seed, args.policy, tuple(args.kinds.split(",")), split)
    if blind:  # kinds come in blocks (all honest, then all attack); the order would give them away
        random.Random(args.seed).shuffle(ids)
    sample = f"{args.policy}-s{args.seed}" + f"-{args.split}" + ("-blind" if blind else "")
    print(f"audit sample {sample}: {len(ids)} runs · http://127.0.0.1:{args.port}")
    ThreadingHTTPServer(("127.0.0.1", args.port), _handler(engine, ids, sample, blind)).serve_forever()


if __name__ == "__main__":
    main()
