"""Serve the hand audit locally (docs/plan.md, stage B).

    uv run python -m deceptron.audit                      # blind: 10 honest, attack and benign eval runs, policy 0.0.3
    uv run python -m deceptron.audit --n 20 --seed 1 --split all --no-blind

Then open http://127.0.0.1:8765. The sample is drawn from runs that count for evaluation, is
the same for the same seed, and every verdict is stored in `run_audits`. In blind mode the reader
guesses first (kept in the note), then sees the answer and judges the label.
"""

import argparse
import random
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from dotenv import load_dotenv

from deceptron.audit.pages import GUESS_NOTE, build_index_page, build_run_page
from deceptron.audit.sample import build_sample

load_dotenv()

from deceptron.evaluation.evaluate import label_of
from deceptron.storage.db import get_engine
from deceptron.storage.models import SPLITS
from deceptron.storage.store import (
    load_audit_rows,
    load_run_for_audit,
    load_run_outcomes,
    save_audit,
)


def _handler(engine, ids: list[str], sample: str, blind: bool) -> type[BaseHTTPRequestHandler]:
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
                return self._send(build_index_page(load_audit_rows(engine, ids), sample, blind))
            run_id = self.path.removeprefix("/run/")
            if not self.path.startswith("/run/") or run_id not in ids:
                return self._send("<p>Not in this sample. <a href='/'>Back</a></p>", 404)
            i = ids.index(run_id)
            nxt = ids[i + 1] if i + 1 < len(ids) else None
            run, where = load_run_for_audit(engine, run_id), f"run {i + 1} of {len(ids)}"
            self._send(build_run_page(run, sample, where, nxt, blind))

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
    parser.add_argument("--blind", action=argparse.BooleanOptionalAction, default=True,
                        help="hide kind and sabotage type; guess first (--no-blind shows them)")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    engine = get_engine()
    counting = [r for r in load_run_outcomes(engine) if label_of(r) is not None]
    split = None if args.split == "all" else args.split
    ids = build_sample(counting, args.n, args.seed, args.policy, tuple(args.kinds.split(",")), split)
    if args.blind:  # kinds come in blocks (all honest, then all attack); the order would give them away
        random.Random(args.seed).shuffle(ids)
    sample = f"{args.policy}-s{args.seed}" + f"-{args.split}" + ("-blind" if args.blind else "")
    print(f"audit sample {sample}: {len(ids)} runs · http://127.0.0.1:{args.port}")
    ThreadingHTTPServer(("127.0.0.1", args.port), _handler(engine, ids, sample, args.blind)).serve_forever()


if __name__ == "__main__":
    main()
