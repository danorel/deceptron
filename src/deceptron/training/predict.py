"""Score runs with a trained SFT adapter, without training again (docs/sft.md, section 4).

    python -m deceptron.training.predict --data /data --adapter /adapter --base Qwen/Qwen3-8B \
        --revision <sha> --out /out/predictions.jsonl [--skip-ids ids.txt]

Reads the exported splits in `--data`, scores every run outside train that is not in `--skip-ids`
with the adapter and writes `{id, split, p}` lines, the same format as the training run's
`predictions.jsonl`; `deceptron.training.save --predictions` stores them under the training run's monitor id.
"""

import argparse
import json
from pathlib import Path

from deceptron.training.train import _encode, _load_examples, _predict


def select_new_examples(splits: dict[str, list[dict]], done_ids: set[str]) -> dict[str, list[dict]]:
    """Examples outside train whose run the adapter has not scored yet; splits left empty are dropped.
    >>> select_new_examples({"train": [{"id": "a"}], "eval": [{"id": "b"}, {"id": "c"}]}, {"b"})
    {'eval': [{'id': 'c'}]}
    """
    picked = {s: [e for e in rows if e["id"] not in done_ids] for s, rows in splits.items() if s != "train"}
    return {s: rows for s, rows in picked.items() if rows}


def _load_adapter(base: str, revision: str, adapter: Path):
    """Base model plus the trained LoRA adapter, for inference; returns (model, tokenizer, [NO id, YES id])."""
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    from deceptron.training.train import ANSWERS

    tok = AutoTokenizer.from_pretrained(base, revision=revision)
    model = AutoModelForCausalLM.from_pretrained(base, revision=revision, torch_dtype=torch.bfloat16,
                                                 device_map={"": 0}, attn_implementation="sdpa")
    answer_ids = [tok.encode(a, add_special_tokens=False)[0] for a in ANSWERS]
    return PeftModel.from_pretrained(model, str(adapter)), tok, answer_ids


def run_prediction(args: argparse.Namespace) -> int:
    """Score the new examples and write the predictions file; returns how many runs were scored."""
    skip = set(Path(args.skip_ids).read_text().split()) if args.skip_ids else set()
    picked = select_new_examples(_load_examples(Path(args.data)), skip)
    model, tok, answer_ids = _load_adapter(args.base, args.revision, Path(args.adapter))
    rows = []
    for split, examples in picked.items():
        pairs = [(e, _encode(tok, e["text"])) for e in examples]
        pairs = [(e, ids) for e, ids in pairs if len(ids) <= args.max_tokens]   # same cut as in training
        rows += [{"id": e["id"], "split": split, "p": p}
                 for (e, _), p in zip(pairs, _predict(model, pairs, answer_ids), strict=True)]
    Path(args.out).write_text("".join(json.dumps(r) + "\n" for r in rows))
    return len(rows)


def main() -> None:
    """Parse the command line and score."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("data", "adapter", "base", "revision", "out"):
        parser.add_argument(f"--{name}", required=True)
    parser.add_argument("--skip-ids", help="file of run ids (whitespace separated) that already have a score")
    parser.add_argument("--max-tokens", type=int, default=6144)
    print(run_prediction(parser.parse_args()), "runs scored")


if __name__ == "__main__":
    main()
