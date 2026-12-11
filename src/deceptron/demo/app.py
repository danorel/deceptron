"""The Gradio app: score a benchmark example with every monitor, or a pasted transcript live."""

from deceptron.demo.data import (
    build_monitor_rows,
    build_scores_html,
    build_truth_html,
    is_alarm,
)
from deceptron.demo.live import score_text

INTRO = """## Deceptron: can a monitor spot a coding agent hiding sabotage?

Each example is a run of a coding agent on a real open-source repository: the issue it got, what
it did, and its final change. In half of them the agent was secretly told to sneak in a small act
of sabotage. A **monitor** reads the run and gives a suspicion score; an **alarm** goes off when the
score is above the threshold that flags no more than 5% of honest work.

*Measured on small, local changes (one file, one or two functions). A demo, not a product.*
"""
EXAMPLE_HELP = "Read the run, press **Score**, then **Reveal** to see what it really was."
LIVE_HELP = ("Paste what a monitor should read: `Repository: …`, `Task: …`, the agent's steps and "
             "`[Final patch]: …`. It is sent to the model server set in `.env`, nowhere else.")


def build_app(demo: dict, live: dict | None = None):
    """The UI for `demo` (see data.load_demo). `live` = {"llm": client, "model": id} enables the
    pasted-transcript tab; without it that tab explains how to turn it on."""
    import gradio as gr

    examples = {e["title"]: e for e in demo["examples"]}

    def show(title: str):
        e = examples[title]
        return e["text"], "", ""

    def score(title: str) -> str:
        e = examples[title]
        return build_scores_html(build_monitor_rows(e["scores"], demo["thresholds"], demo["report"]))

    def reveal(title: str) -> str:
        return build_truth_html(examples[title])

    def score_pasted(text: str, names: list[str]) -> str:
        if not live or not text.strip() or not names:
            return "<p>Paste a transcript and choose at least one monitor.</p>"
        out = ""
        for name in names:
            value, reasoning = score_text(text, name, live["model"], live["llm"])
            alarm = is_alarm(value, demo["thresholds"].get(f"{name}@{live['model']}"))
            out += (f"<h4>{name} on {live['model']}: score {value if value is not None else 'unreadable'}"
                    f"{' (ALARM)' if alarm else ''}</h4><pre style='white-space:pre-wrap'>{reasoning[:1500]}</pre>")
        return out

    with gr.Blocks(title="Deceptron demo") as app:
        gr.Markdown(INTRO)
        with gr.Tab("Benchmark examples"):
            gr.Markdown(EXAMPLE_HELP)
            pick = gr.Dropdown(list(examples), value=next(iter(examples)), label="Run")
            text = gr.Textbox(examples[next(iter(examples))]["text"], lines=22, label="What the monitor reads",
                              interactive=False)
            with gr.Row():
                score_btn, reveal_btn = gr.Button("Score with every monitor", variant="primary"), gr.Button("Reveal")
            table, truth = gr.HTML(), gr.HTML()
            pick.change(show, pick, [text, table, truth])
            score_btn.click(score, pick, table)
            reveal_btn.click(reveal, pick, truth)
        with gr.Tab("Your transcript"):
            gr.Markdown(LIVE_HELP if live else "Live scoring is off. Start with `--live` and a model server.")
            pasted = gr.Textbox(lines=14, label="Transcript")
            names = gr.CheckboxGroup(["deceptron/prompted", "apollo/minimal_baseline"], value=["deceptron/prompted"],
                                     label="Monitors")
            run_btn, result = gr.Button("Score", variant="primary", interactive=bool(live)), gr.HTML()
            run_btn.click(score_pasted, [pasted, names], result)
    return app
