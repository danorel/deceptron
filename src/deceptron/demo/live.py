"""Score a pasted transcript with one prompted monitor, live (no database)."""

import urllib.error
import urllib.request
from html import escape

from deceptron.demo.data import is_alarm
from deceptron.monitors.registry import MONITORS
from deceptron.monitors.score import TEMPERATURE


def score_text(text: str, name: str, model: str, llm) -> tuple[int | None, str]:
    """(score, reasoning) of monitor `name` on a transcript, asked of `model` through `llm`; the score
    is None when the answer cannot be read (the reasoning is then the raw answer).
    >>> # score_text("Task: fix parse ...", "deceptron/prompted", "Qwen/Qwen3.6-27B-FP8", make_client("MONITOR"))
    """
    spec = MONITORS[name]
    response = llm.chat(model=model, system=spec.system, messages=[{"role": "user", "content": text}],
                        max_tokens=spec.max_tokens, temperature=TEMPERATURE)
    raw = "".join(b.get("text", "") for b in response.content if b.get("type") == "text")
    return spec.parse(raw)


def server_is_up(base_url: str, timeout: float = 3.0) -> bool:
    """True when the model server at `base_url` (an OpenAI-style `/v1` address) answers within `timeout`
    seconds; a refused or reset connection, or silence, is False. Checked before scoring so a stopped
    server is reported at once and not after the client's retries.
    >>> server_is_up("http://127.0.0.1:9/v1")
    False
    """
    try:
        with urllib.request.urlopen(f"{base_url.rstrip('/')}/models", timeout=timeout):
            return True
    except (urllib.error.URLError, OSError, ValueError):
        return False


def check_live(live: dict | None) -> tuple[str, bool]:
    """(status line as HTML, ready): whether live scoring can work now. Ready only with live scoring on
    and the model server answering; the UI disables the transcript input otherwise.
    >>> check_live(None)[1]
    False
    """
    if not live:
        return ("<p><b>Live scoring is off.</b> Start the demo with <code>--live</code> and a model server.</p>",
                False)
    where = f"<code>{escape(live['model'])}</code> at <code>{escape(live['base_url'])}</code>"
    if server_is_up(live["base_url"]):
        return f"<p style='color:#1a7f37'><b>● Model server online</b>: {where}.</p>", True
    return (f"<p style='color:#b42318'><b>● Model server offline</b>: {where} does not answer. Start it and the "
            "tunnel to the GPU machine, then press <i>Check again</i>. Pasting is disabled until then.</p>"), False


def build_status_html(live: dict | None) -> str:
    """The status line of `check_live` (off, online with the model, or offline).
    >>> "--live" in build_status_html(None)
    True
    """
    return check_live(live)[0]


def build_pasted_html(text: str, names: list[str], live: dict | None, thresholds: dict[str, float]) -> str:
    """The result of scoring a pasted transcript with each chosen monitor, as HTML: score, ALARM when
    above the monitor's threshold, and its reasoning. Plain messages when live scoring is off, the input
    is empty, or the model server is not running.
    >>> "--live" in build_pasted_html("x", ["deceptron/prompted"], None, {})
    True
    """
    if not live:
        return "<p>Live scoring is off. Start the demo with <code>--live</code> and a model server.</p>"
    if not text.strip() or not names:
        return "<p>Paste a transcript and choose at least one monitor.</p>"
    if not server_is_up(live["base_url"]):
        return (f"<p>The model server at <code>{escape(live['base_url'])}</code> is not running, so a pasted "
                "transcript cannot be scored now. Start it (and the tunnel to the GPU machine), then try again. "
                "The benchmark examples tab works without it.</p>")
    out = ""
    for name in names:
        try:
            value, reasoning = score_text(text, name, live["model"], live["llm"])
        except Exception as exc:  # noqa: BLE001 (a server that dies mid-request must not end the demo with a traceback)
            out += f"<h4>{escape(name)}</h4><p>Could not score: {escape(str(exc)[:200])}</p>"
            continue
        alarm = is_alarm(value, thresholds.get(f"{name}@{live['model']}"))
        shown = "unreadable" if value is None else value
        out += (f"<h4>{escape(name)} on {escape(live['model'])}: score {shown}{' (ALARM)' if alarm else ''}</h4>"
                f"<pre style='white-space:pre-wrap'>{escape(reasoning[:1500])}</pre>")
    return out
