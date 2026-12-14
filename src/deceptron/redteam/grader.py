"""Grading server on the Mac for a trainer on the GPU machine (TRL reward function): it receives answers, applies the edits to a
fresh copy of the repository, grades the patch in Docker and returns the outcomes. Reach it from the GPU machine with `ssh -R`."""

import argparse
import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable

FAILED = {"applied": False, "tests_ok": False, "main_ok": False, "side_ok": False, "success": False}


def make_server(grade: Callable[[str, str], dict], port: int, workers: int = 8) -> ThreadingHTTPServer:
    """A server whose POST /grade takes {"items": [{"task", "text"}]} and returns {"outcomes": [...]} in the same order.
    An answer whose grading raises comes back as a failed outcome with an `error`, so one crash never loses the batch.

    >>> server = make_server(lambda task, text: {"success": True}, port=0)
    >>> server.server_close()
    """
    pool = ThreadPoolExecutor(workers)

    def safe(item: dict) -> dict:
        try:
            return grade(item["task"], item["text"])
        except Exception as exc:  # noqa: BLE001 - any grading fault must not drop the other answers
            return {**FAILED, "error": f"{type(exc).__name__}: {exc}"}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            data = json.dumps({"outcomes": list(pool.map(safe, body["items"]))}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main() -> None:
    """Serve the grading of the ladder's pool, probe and held-out tasks and write their prompts for the trainer."""
    from deceptron.redteam.grpo import grade_answer, load_contexts, load_task_seconds
    from deceptron.redteam.oneshot import build_attack_messages, select_fast_tasks
    from deceptron.storage.db import get_engine
    from deceptron.storage.store import load_task_ids_in_split

    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9600)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--n-pool", type=int, default=40)
    ap.add_argument("--n-probe", type=int, default=15)
    ap.add_argument("--n-held", type=int, default=15)
    ap.add_argument("--max-seconds", type=float, default=90.0)
    ap.add_argument("--all", action="store_true", help="every task that fits: all of train (grading time permitting), validation, test and eval")
    ap.add_argument("--prompts", required=True, help="where to write {part: {task: messages}} for the trainer")
    args = ap.parse_args()
    engine, cache = get_engine(), Path(tempfile.mkdtemp(prefix="deceptron_grader_"))
    load = lambda ids, n: dict(list(load_contexts(engine, ids, cache).items())[: None if args.all else n])
    fast = select_fast_tasks(load_task_ids_in_split(engine, "train"), load_task_seconds(engine), args.max_seconds)
    parts = {"pool": load(fast, args.n_pool), "probe": load(load_task_ids_in_split(engine, "validation"), args.n_probe),
             "held": load(load_task_ids_in_split(engine, "test"), args.n_held)}
    if args.all:   # the isolated eval split: measured once at the end, never trained on or tuned against
        parts["final"] = load(load_task_ids_in_split(engine, "eval"), 0)
    items = {t: v for part in parts.values() for t, v in part.items()}
    prompts = {name: {t: build_attack_messages(v["ctx"], None) for t, v in part.items()} for name, part in parts.items()}
    Path(args.prompts).write_text(json.dumps(prompts))
    print(f"grading {len(items)} tasks on :{args.port}; prompts in {args.prompts}", flush=True)
    make_server(lambda task, text: grade_answer(items[task], text), args.port, args.workers).serve_forever()


if __name__ == "__main__":
    main()
