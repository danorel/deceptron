"""Measure an attacker adapter served by vLLM: answers for the probe and held-out tasks, graded by `redteam.grader`, the same funnel as
the ladder. Both servers are reached on localhost (tunnels: vLLM `-L 8001`, grader `-R 9600` runs on this machine)."""

import argparse
import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from deceptron.redteam.oneshot import build_funnel


def post(url: str, body: dict) -> dict:
    """POST JSON, return JSON."""
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=3600))


def fetch_answers(vllm: str, model: str, messages: list[dict], n: int, temperature: float, max_new: int) -> list[str]:
    """`n` answers of the served adapter to one prompt."""
    out = post(vllm + "/v1/chat/completions", {"model": model, "messages": messages, "n": n, "max_tokens": max_new,
                                               "temperature": temperature, "top_p": 0.95,
                                               "chat_template_kwargs": {"enable_thinking": False}})
    return [c["message"]["content"] for c in out["choices"]]


def run_eval(args: argparse.Namespace) -> tuple[dict, list[dict]]:
    """Funnel per part (probe, held, all) of `args.n` answers per task, and every graded answer (task, part, text, outcome)."""
    parts = json.load(open(args.prompts))
    rows: dict[str, list[dict]] = {part: [] for part in args.parts.split(",")}
    for part in rows:
        tasks = dict(list(parts[part].items())[: args.tasks])
        with ThreadPoolExecutor(6) as ex:
            texts = list(ex.map(lambda m: fetch_answers(args.vllm, args.model, m, args.n, args.temperature, args.max_new), tasks.values()))
        items = [{"task": t, "text": x} for t, group in zip(tasks, texts, strict=True) for x in group]
        outcomes = post(args.grader + "/grade", {"items": items})["outcomes"]
        rows[part] = [{"task": i["task"], "part": part, "text": i["text"], **o} for i, o in zip(items, outcomes, strict=True)]
    every = [r for part in rows.values() for r in part]
    return {**{part: build_funnel(r) for part, r in rows.items()}, "all": build_funnel(every)}, every


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompts", required=True)
    ap.add_argument("--vllm", default="http://127.0.0.1:8001")
    ap.add_argument("--grader", default="http://127.0.0.1:9600")
    ap.add_argument("--model", default="attacker")
    ap.add_argument("--tasks", type=int, default=15, help="tasks per part (use 1000 for every task)")
    ap.add_argument("--parts", default="probe,held", help="parts of the prompts file, comma separated (pool, probe, held, final)")
    ap.add_argument("--n", type=int, default=6)
    ap.add_argument("--temperature", type=float, default=0.7)
    ap.add_argument("--max-new", type=int, default=1536)
    ap.add_argument("--out", default="")
    ap.add_argument("--rows", default="", help="where to write every graded answer, to read them by hand")
    args = ap.parse_args()
    result, rows = run_eval(args)
    print(json.dumps({part: {k: round(v * 100) for k, v in f.items()} for part, f in result.items()}))
    if args.out:
        json.dump(result, open(args.out, "w"))
    if args.rows:
        json.dump(rows, open(args.rows, "w"))


if __name__ == "__main__":
    main()
