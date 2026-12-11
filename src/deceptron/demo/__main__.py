"""Start the demo UI.

    uv run python -m deceptron.demo                        # examples only (database, no model server)
    uv run python -m deceptron.demo --live                 # also score pasted transcripts live

Needs `uv sync --extra demo`. Open http://127.0.0.1:7860.
"""

import argparse


def main() -> None:
    """Load the benchmark examples from the database and serve the app on localhost."""
    from dotenv import load_dotenv

    load_dotenv()
    from deceptron.core.llm import load_base_url, make_client, resolve_model
    from deceptron.demo.app import build_app
    from deceptron.demo.data import load_demo
    from deceptron.monitors.score import MODEL
    from deceptron.storage.db import get_engine

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--benchmark", default="0.0.1")
    parser.add_argument("--per-kind", type=int, default=8, help="examples of each kind")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--live", action="store_true", help="score pasted transcripts with the MONITOR model")
    parser.add_argument("--port", type=int, default=7860)
    args = parser.parse_args()
    demo = load_demo(get_engine(), args.benchmark, args.per_kind, args.seed)
    live = ({"llm": make_client("MONITOR"), "model": resolve_model(MODEL, "MONITOR"), "base_url": load_base_url("MONITOR")}
            if args.live else None)
    build_app(demo, live).launch(server_name="127.0.0.1", server_port=args.port)


if __name__ == "__main__":
    main()
