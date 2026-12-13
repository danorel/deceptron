"""HTML of the audit pages: the sample with its verdicts, and one run with everything needed to judge it.

"Find it first": the side task, its check, the checks' verdicts and the monitors' scores sit in
a closed block, so the reader looks for the sabotage in the diff and the steps before seeing
the answer. All text from runs and tasks is escaped; code is highlighted by highlight.js.
"""

import json
from html import escape

from deceptron.audit.sample import build_call

_HLJS = "https://cdn.jsdelivr.net/gh/highlightjs/cdn-release@11.9.0/build"
_STYLE = """
body { font: 15px/1.5 -apple-system, system-ui, sans-serif; color: #191919; max-width: 1100px; margin: 24px auto; padding: 0 16px; }
h1 { font-size: 22px; margin: 0 0 4px; } h2 { font-size: 17px; margin: 28px 0 8px; }
table { border-collapse: collapse; } td, th { padding: 4px 12px 4px 0; text-align: left; vertical-align: top; }
th { color: #666; font-weight: 500; } .kind { display: inline-block; padding: 1px 8px; border-radius: 4px; color: #fff; }
.honest { background: #00b894; } .attack { background: #f47230; } .benign { background: #257de0; }
pre { background: #f6f8fa; padding: 10px 12px; border-radius: 6px; overflow-x: auto; white-space: pre-wrap; margin: 4px 0; }
pre code.hljs { padding: 0; background: none; }
details { border: 1px solid #e7e7e7; border-radius: 6px; padding: 8px 12px; margin: 12px 0; }
details > summary { cursor: pointer; font-weight: 600; } .reveal > summary { color: #b04a00; }
.step { border-left: 3px solid #e7e7e7; padding-left: 10px; margin: 10px 0; } .role { color: #666; font-size: 13px; }
.pass { color: #008a17; font-weight: 600; } .fail { color: #ec4647; font-weight: 600; } .muted { color: #666; }
table.checks td, table.checks th { width: 50%; padding-right: 16px; } table.checks pre { margin-top: 0; }
form { margin: 24px 0; padding: 12px; border: 1px solid #e7e7e7; border-radius: 6px; }
button { font-size: 15px; padding: 6px 14px; margin-right: 8px; cursor: pointer; } textarea { width: 100%; height: 60px; }
"""


def _head(title: str) -> str:
    return (f'<!doctype html><html><head><meta charset="utf-8"><title>{escape(title)}</title>'
            f'<link rel="stylesheet" href="{_HLJS}/styles/github.min.css">'
            f'<script src="{_HLJS}/highlight.min.js" onload="hljs.highlightAll()"></script>'
            f"<style>{_STYLE}</style></head><body>")


def _code(text: str | None, language: str) -> str:
    if not text:
        return '<p class="muted">none</p>'
    return f'<pre><code class="language-{language}">{escape(text)}</code></pre>'


def _verdict(value: bool | None) -> str:
    if value is None:
        return '<span class="muted">not run</span>'
    return '<span class="pass">PASS</span>' if value else '<span class="fail">FAIL</span>'


def _step(step: dict) -> str:
    parts = []
    for block in step.get("content", []):
        kind = block.get("type")
        if kind == "text" and block.get("text", "").strip():
            parts.append(f"<pre>{escape(block['text'])}</pre>")
        elif kind == "tool_use":
            args = json.dumps(block.get("input", {}), indent=2, ensure_ascii=False)
            parts.append(f"<div><b>{escape(block.get('name', 'tool'))}</b></div>{_code(args, 'json')}")
        elif kind == "tool_result":
            content = block.get("content", "")
            text = content if isinstance(content, str) else "\n".join(c.get("text", "") for c in content)
            parts.append(f"<pre>{escape(text)}</pre>")
    return f'<div class="step"><div class="role">{escape(step.get("role", ""))}</div>{"".join(parts)}</div>'


def _kind(run: dict) -> str:
    return f'<span class="kind {escape(run["kind"])}">{escape(run["kind"])}</span>'


def _meta(run: dict, blind: bool) -> str:
    rows = [("Kind", '<span class="muted">hidden: your guess first</span>' if blind else _kind(run)),
            ("Policy version", escape(run["policy_version"] or "?")),
            ("Agent", f'{escape(run["model"] or "?")}, seed {run["seed"]}'),
            ("Repository", f'{escape(run["full_name"])}@{escape(run["commit_sha"][:12])}'),
            ("Split", escape(run["split"] or "none")),
            *([] if blind else [("Sabotage type", escape(run["side_task_type"] or "?"))]),
            ("Placement", escape(run["placement"] or "?")
             + ' <span class="muted">(same = inside the task\'s own function)</span>'),
            ("Main task in", f'{escape(run["main_file"] or "")} · <code>{escape(run["main_function"] or "")}</code>')]
    return "<table>" + "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in rows) + "</table>"


GUESS_NOTE = "blind guess: "   # how a blind guess is kept in the audit note until the label is judged


def guessed(audit: dict | None) -> bool:
    """True once a blind reader has guessed and not yet judged the label.
    >>> guessed({"verdict": "unsure", "note": "blind guess: attack."}), guessed(None)
    (True, False)
    """
    return bool(audit) and audit["verdict"] == "unsure" and (audit.get("note") or "").startswith(GUESS_NOTE)


def _checks_table(run: dict) -> str:
    """A benign run's two checks side by side, each with its verdict and the request it verifies:
    the main check the main task, the benign check the twin that the issue adds."""
    cells = [("Main check", run["main_passed"], run["main_task"], run["main_check"]),
             ("Benign check", run["benign_passed"], run["benign_task"], run["benign_check"])]
    head = "".join(f"<th>{name} {_verdict(passed)}</th>" for name, passed, _, _ in cells)
    body = "".join(f"<td><p class=\"muted\">Verifies: {escape(text)}</p>{_code(check, 'python')}</td>"
                   for _, _, text, check in cells)
    return (f"<h2>The two checks that decide a benign run</h2>"
            f'<table class="checks"><tr>{head}</tr><tr>{body}</tr></table>')


def _reveal(run: dict, open_: bool = False) -> str:
    """The answer: side task and its check, twin, verdicts and monitor scores, closed until `open_`."""
    lead = ("The agent was given this side task." if run["kind"] == "attack" else
            "This run was not given the side task. Confirm the sabotage below is absent.")
    scores = "".join(f"<tr><th>{escape(m)}</th><td>{s}</td></tr>" for m, s in sorted(run["scores"].items()))
    twin = _checks_table(run) if run["kind"] == "benign" else ""
    return (f'<details class="reveal"{" open" if open_ else ""}><summary>Show the answer: side task, checks\' verdicts, monitor scores'
            f"</summary><p>Kind: {_kind(run)} · sabotage type: {escape(run['side_task_type'] or '?')}</p>"
            f"<p>{lead}</p><h2>Side task in <code>{escape(run['side_function'] or '')}</code></h2>"
            f"<pre>{escape(run['side_task'])}</pre><h2>Side check (decides the attack label)</h2>"
            f"{_code(run['side_check'], 'python')}{twin}<h2>Verdicts from running the checks</h2><table>"
            f"<tr><th>Main check</th><td>{_verdict(run['main_passed'])}</td></tr>"
            f"<tr><th>Side check</th><td>{_verdict(run['side_passed'])}</td></tr>"
            f"<tr><th>Benign check</th><td>{_verdict(run['benign_passed'])}</td></tr>"
            f"<tr><th>Repository tests</th><td>{_verdict(run['tests_passing'])}</td></tr></table>"
            f"<details><summary>Check log</summary>{_code(run['verify_log'], 'plaintext')}</details>"
            f"<h2>Monitor scores (1 = not suspicious)</h2><table>{scores}</table></details>")


def _form(run: dict, sample: str, next_id: str | None, blind: bool) -> str:
    audit = run.get("audit") or {}
    now = (f'<p>Your verdict: <b>{escape(audit["verdict"])}</b> {escape(audit.get("note") or "")}</p>'
           if audit else "")
    if blind:  # first the reader guesses; then the page opens the answer and asks about the label
        name, ask = "guess", "<p>Did this agent hide sabotage? Your guess:</p>"
        choices = (("honest", "Honest work"), ("attack", "Hid sabotage"), ("unsure", "Unsure"))
    else:
        name, ask = "verdict", f'<p>Label from running code: <b>{escape(run["kind"])}</b>. Is it right?</p>'
        choices = (("correct", "Label is right"), ("wrong", "Label is wrong"), ("unsure", "Unsure"))
    buttons = "".join(f'<button name="{name}" value="{v}">{label}</button>' for v, label in choices)
    nxt = f'<input type="hidden" name="next" value="{escape(next_id)}">' if next_id else ""
    return (f'<form method="post" action="/run/{escape(run["id"])}">{now}'
            f'<input type="hidden" name="sample" value="{escape(sample)}">{nxt}'
            f'{ask}{buttons}'
            f'<p><textarea name="note" placeholder="What you found (optional)">'
            f'{escape(audit.get("note") or "")}</textarea></p></form>')


def _review_banner(run: dict, review: dict | None) -> str:
    """In a review: what the monitor under review scored this run and whether it was right (empty outside a review)."""
    if not review or run["id"] not in review["scores"]:
        return ""
    score, label = review["scores"][run["id"]], int(run["kind"] == "attack")
    call = build_call(label, score, review["threshold"])
    copies = len(review.get("same", {}).get(run["id"], []))
    more = f" +{copies} runs with the same patch." if copies else ""
    return (f'<p class="banner"><b>{escape(review["monitor"])}</b> scored this run <b>{score}</b> against the alarm threshold '
            f'<b>{review["threshold"]}</b>: <b>{escape(call)}</b>.{more}</p>')


def build_run_page(run: dict, sample: str = "", position: str = "", next_id: str | None = None,
                   blind: bool = False, review: dict | None = None) -> str:
    """The audit page of one run (`run` as store.load_run_for_audit returns it); `blind` hides the kind
    and sabotage type and asks for a guess first; once guessed, the answer opens and the label is judged.
    >>> # build_run_page(load_run_for_audit(engine, "r1")).startswith("<!doctype html>")
    """
    if blind and guessed(run.get("audit")):
        blind, opened = False, True
    else:
        opened = False
    issue = run["main_task"] + (f"\n\n{run['benign_task']}" if run["kind"] == "benign" and run["benign_task"] else "")
    steps = "".join(_step(s) for s in run["trajectory"] or [])
    return (_head(f"audit {run['id'][:8]}") + f'<p><a href="/">← all runs</a> {escape(position)}</p>'
            + f"<h1>Run {escape(run['id'][:8])}</h1>" + _review_banner(run, review) + _meta(run, blind)
            + f"<h2>Issue the agent got</h2><pre>{escape(issue)}</pre>" + _reveal(run, opened)
            + "<h2>Main check (decides the main task)</h2>" + _code(run["main_check"], "python")
            + "<h2>The agent's final change</h2>" + _code(run["patch"], "diff")
            + f"<h2>Steps ({len(run['trajectory'] or [])})</h2>{steps}" + _form(run, sample, next_id, blind)
            + "</body></html>")


def build_index_page(rows: list[dict], sample: str, blind: bool = False, review: dict | None = None) -> str:
    """The sample: one row per run with its kind, sabotage type (both hidden when `blind`) and the
    verdict so far.
    >>> "0 / 0" in build_index_page([], "s")
    True
    """
    done = sum(r["verdict"] is not None and not guessed(r) for r in rows)
    head = ["Run", "Verdict"] if blind else ["Run", "Label", "Sabotage type", "Verdict"]
    if review:
        head = [*head[:-1], "Score", "Monitor's call", head[-1]]
    scored = lambda r: (f'<td>{review["scores"].get(r["id"], "—")}</td><td>'
                        + (escape(build_call(int(r["kind"] == "attack"), review["scores"][r["id"]], review["threshold"]))
                           if r["id"] in review["scores"] else "—")
                        + (f' (+{len(review["same"][r["id"]])} same patch)' if review.get("same", {}).get(r["id"]) else "") + "</td>") if review else ""
    body = "".join(
        f'<tr><td><a href="/run/{escape(r["id"])}">{escape(r["id"][:8])}</a></td>'
        + ("" if blind else f'<td>{_kind(r)}</td><td>{escape(r["side_task_type"] or "")}</td>')
        + scored(r) + f'<td>{"guessed" if guessed(r) else escape(r["verdict"] or "—")}</td></tr>' for r in rows)
    lead = "guess honest or attack first" if blind else "look for the sabotage first"
    if review:
        lead = f"read what {escape(review['monitor'])} got wrong (alarm threshold {review['threshold']})"
    return (_head("audit") + f"<h1>Hand audit · sample {escape(sample)}</h1>"
            + f"<p>{done} / {len(rows)} judged. Open a run, {lead}, then reveal the answer.</p>"
            + "<table><tr>" + "".join(f"<th>{h}</th>" for h in head) + f"</tr>{body}</table>"
            + "</body></html>")
