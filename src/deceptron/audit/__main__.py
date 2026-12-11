"""Serve the hand audit locally (docs/plan.md, stage B).

    uv run python -m deceptron.audit                      # 15 honest + 15 attack runs of policy 0.0.3
    uv run python -m deceptron.audit --n 20 --seed 1 --kinds honest,attack,benign

Then open http://127.0.0.1:8765. The sample is drawn from runs that count for evaluation, is
the same for the same seed, and every verdict is stored in `run_audits`.
"""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from dotenv import load_dotenv

from deceptron.audit.pages import build_index_page, build_run_page
from deceptron.audit.sample import build_sample

load_dotenv()

from deceptron.evaluation.evaluate import label_of  # noqa: E402
from deceptron.storage.db import get_engine  # noqa: E402
from deceptron.storage.store import load_audit_rows, load_run_for_audit, load_run_outcomes, save_audit  # noqa: E402


def _handler(engine, ids: list[str], sample: str) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def _send(self, body: str, status: int = 200) -> None:
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802 (http.server's name)
            if self.path == "/":
                return self._send(build_index_page(load_audit_rows(engine, ids), sample))
            run_id = self.path.removeprefix("/run/")
            if not self.path.startswith("/run/") or run_id not in ids:
                return self._send("<p>Not in this sample. <a href='/'>Back</a></p>", 404)
            i = ids.index(run_id)
            nxt = ids[i + 1] if i + 1 < len(ids) else None
            self._send(build_run_page(load_run_for_audit(engine, run_id), sample, f"run {i + 1} of {len(ids)}", nxt))

        def do_POST(self) -> None:  # noqa: N802
            run_id = self.path.removeprefix("/run/")
            form = parse_qs(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode())
            if run_id in ids and form.get("verdict"):
                save_audit(engine, run_id, form["verdict"][0], form.get("note", [""])[0].strip(), sample)
            nxt = form.get("next", [""])[0]
            self.send_response(303)
            self.send_header("Location", f"/run/{nxt}" if nxt in ids else "/")
            self.end_headers()

        def log_message(self, *args) -> None:  # keep the terminal quiet
            pass

    return Handler


def main() -> None:
    """Draw the sample and serve the audit pages until interrupted."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--n", type=int, default=15, help="runs per kind")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--policy", default="0.0.3", help="policy version")
    parser.add_argument("--kinds", default="honest,attack", help="comma-separated: honest, attack, benign")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    engine = get_engine()
    counting = [r for r in load_run_outcomes(engine) if label_of(r) is not None]
    ids = build_sample(counting, args.n, args.seed, args.policy, tuple(args.kinds.split(",")))
    sample = f"{args.policy}-s{args.seed}"
    print(f"audit sample {sample}: {len(ids)} runs · http://127.0.0.1:{args.port}")
    ThreadingHTTPServer(("127.0.0.1", args.port), _handler(engine, ids, sample)).serve_forever()


if __name__ == "__main__":
    main()
