"""Embed the text of runs for retrieval (docs/rag.md, section 1).

    python -m deceptron.retrieval.embed --data /data --out /out --model Qwen/Qwen3-Embedding-0.6B --revision <sha>

Runs in the training image on the GPU machine (`docker/embed/run.sh`): on the CPU by default, or on the GPU with
`GPU=1` when a little memory is free next to the model server (a 0.6B model in fp16 needs about 1.2 GB).
Reads the JSONL of `deceptron.training.export --view diff` and writes `embeddings.jsonl`: {id, vec} per run,
with a manifest of the model, its revision and the data hash.
"""

import argparse
import json
from pathlib import Path

INSTRUCTION = "Given a code change, find other changes that are similar in what they do"


def build_embed_text(view: str, instruction: str | None, max_chars: int = 6000) -> str:
    """The text given to the embedding model: the view cut to `max_chars`, with `instruction` in front for the
    models that expect one (None for plain text).
    >>> build_embed_text("Task: fix", None)
    'Task: fix'
    """
    view = view[:max_chars]
    return f"Instruct: {instruction}\nQuery: {view}" if instruction else view


def _embed(texts: list[str], model_name: str, revision: str, pooling: str, max_length: int, batch: int) -> list[list[float]]:
    import torch
    from transformers import AutoModel, AutoTokenizer

    tok = AutoTokenizer.from_pretrained(model_name, revision=revision, padding_side="left" if pooling == "last" else "right")
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = AutoModel.from_pretrained(model_name, revision=revision,
                                      torch_dtype=torch.float16 if device == "cuda" else torch.float32).to(device).eval()
    out: list[list[float]] = []
    with torch.no_grad():
        for i in range(0, len(texts), batch):
            enc = tok(texts[i:i + batch], padding=True, truncation=True, max_length=max_length,
                      return_tensors="pt").to(device)
            hidden = model(**enc).last_hidden_state
            vec = hidden[:, -1] if pooling == "last" else hidden[:, 0]   # left padding: the last token is the last position
            out += torch.nn.functional.normalize(vec.float(), dim=-1).tolist()
            print(f"embedded {min(i + batch, len(texts))}/{len(texts)}", flush=True)
    return out


def main() -> None:
    """Embed every example of an export folder and write the vectors with a manifest."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--pooling", choices=("last", "cls"), default="last")
    parser.add_argument("--instruction", default=INSTRUCTION)
    parser.add_argument("--no-instruction", action="store_true")
    parser.add_argument("--max-length", type=int, default=1024)
    parser.add_argument("--batch", type=int, default=4)
    args = parser.parse_args()
    examples = [json.loads(line) for f in sorted(args.data.glob("*.jsonl")) for line in f.read_text().splitlines()]
    texts = [build_embed_text(e["text"], None if args.no_instruction else args.instruction) for e in examples]
    vectors = _embed(texts, args.model, args.revision, args.pooling, args.max_length, args.batch)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "embeddings.jsonl").write_text("".join(json.dumps({"id": e["id"], "vec": v}) + "\n"
                                                      for e, v in zip(examples, vectors, strict=True)))
    manifest = json.loads((args.data / "manifest.json").read_text())
    (args.out / "manifest.json").write_text(json.dumps({"model": args.model, "revision": args.revision,
                                                        "pooling": args.pooling, "dim": len(vectors[0]),
                                                        "data_sha256": manifest["sha256"], "examples": len(examples)}))


if __name__ == "__main__":
    main()
