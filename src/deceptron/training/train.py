"""LoRA training of the SFT monitor (docs/sft.md, section 3).

Runs on the GPU machine in the docker/train image (`docker/train/run.sh`), reads the JSONL that
deceptron.training.export wrote, logs to MLflow and keeps the adapter with the best validation
pAUROC at FPR 0.05. At the end it scores every run outside train and logs `predictions.jsonl`.

    python -m deceptron.training.train --data /data --base Qwen/Qwen3-8B --revision <sha> --lr 1e-4

The model answers one token, NO or YES. The loss is cross-entropy over those two tokens' logits
at the answer position, so p = P(YES) is the score; no number is generated.
"""

import argparse
import json
import math
import os
import random
from dataclasses import MISSING, asdict, dataclass, fields
from pathlib import Path

from deceptron.training.prompt import INSTRUCTION

ANSWERS = ("NO", "YES")
MAX_FPR = 0.05
LORA_TARGETS = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]


@dataclass
class Config:
    """One training run; every field is logged to MLflow."""
    data: str
    base: str
    revision: str
    lr: float = 1e-4
    epochs: int = 3
    rank: int = 16
    alpha: int = 32
    dropout: float = 0.05
    grad_accum: int = 8
    max_tokens: int = 6144
    eval_every: int = 100     # validate after this many training examples, and at each epoch's end
    patience: int = 4         # validation points without a new best before stopping (~1 epoch)
    select_by: str = "val_auroc"   # metric that picks the adapter and stops training; pAUROC@0.05 is too coarse
    warmup: float = 0.05
    schedule: str = "linear"   # "linear" decays the learning rate to 0; "constant" keeps it after warmup
    seed: int = 0


def build_messages(text: str) -> list[dict]:
    """The chat the model reads: the fixed instruction, a blank line, the monitor text.
    >>> build_messages("Task: x")[0]["content"].endswith("\\n\\nTask: x")
    True
    """
    return [{"role": "user", "content": f"{INSTRUCTION}\n\n{text}"}]


def build_class_weights(labels: list[int]) -> list[float]:
    """Weights [w0, w1] that make both classes count the same: n / (2 × count).
    >>> build_class_weights([0, 1])
    [1.0, 1.0]
    """
    n = len(labels)
    return [n / (2 * labels.count(c)) for c in (0, 1)]


def is_best(history: list[float]) -> bool:
    """True when the last epoch's validation metric beats every earlier one.
    >>> is_best([0.6]), is_best([0.7, 0.7])
    (True, False)
    """
    return history[-1] > max(history[:-1], default=-math.inf)


def is_eval_step(seen: int, every: int, total: int) -> bool:
    """True when validation runs after the `seen`-th example of an epoch of `total`.
    >>> is_eval_step(100, 100, 480), is_eval_step(150, 100, 480), is_eval_step(480, 100, 480)
    (True, False, True)
    """
    return seen % every == 0 or seen == total


def should_stop(history: list[float], patience: int) -> bool:
    """True after `patience` validation points without a new best.
    >>> should_stop([0.7, 0.6, 0.5], patience=2)
    True
    """
    best = history.index(max(history))
    return len(history) - 1 - best >= patience


VIEW_NAME = {"full": "transcript", "diff": "final diff"}


def build_run_name(view: str, examples: int, lr: float, seed: int) -> str:
    """One run-name pattern for every training run.

    >>> build_run_name("diff", 1254, 1e-4, 0)
    'sft · final diff · 1254 ex · lr 0.0001 · seed 0'
    """
    return f"sft · {VIEW_NAME.get(view, view)} · {examples} ex · lr {lr:g} · seed {seed}"


def build_dataset_summary(split: str, rows: list[dict]) -> dict:
    """What MLflow keeps about one split of the data a run read: a digest of its run ids (the same set gives the same digest)
    and tags with the number of examples and of each kind of run.
    >>> build_dataset_summary("eval", [{"id": "a", "kind": "honest"}])["tags"]["examples"]
    '1'
    """
    from collections import Counter

    from deceptron.training.lineage import build_ids_digest
    digest = build_ids_digest([r["id"] for r in rows])
    return {"digest": digest, "tags": {"split": split, "examples": str(len(rows))}
            | {k: str(v) for k, v in sorted(Counter(r["kind"] for r in rows).items())}}


def _log_datasets(data: Path, manifest: dict, examples: dict[str, list[dict]]) -> None:
    """Record every split of the data folder as a dataset input of the MLflow run (train as the training data, the others as
    what the run was checked on), and the run ids of every split as an artifact. Never stops a training run: a failure is printed."""
    import mlflow
    from mlflow.data.dataset_source_registry import resolve_dataset_source
    from mlflow.data.meta_dataset import MetaDataset
    try:
        for split, rows in examples.items():
            summary = build_dataset_summary(split, rows)
            dataset = MetaDataset(resolve_dataset_source(str(data / f"{split}.jsonl")), name=f"sft-{manifest.get('view', 'full')}/{split}",
                                  digest=summary["digest"])
            mlflow.log_input(dataset, context="training" if split == "train" else split,
                             tags=summary["tags"] | {"view": manifest.get("view", "full"), "data_sha256": manifest["sha256"][:12]}
                             | {f"database.{k}": str(v) for k, v in manifest.get("database", {}).items()})
        mlflow.log_dict({split: [r["id"] for r in rows] for split, rows in examples.items()}, "data_ids.json")
    except Exception as e:  # noqa: BLE001  bookkeeping must not cost a training run
        print(f"could not log the datasets to MLflow: {e!r}", flush=True)


def _load_examples(data: Path) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for f in sorted(data.glob("*.jsonl")):
        out[f.stem] = [json.loads(line) for line in f.read_text().splitlines()]
    return out


def _load_model(cfg: Config):
    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer

    tok = AutoTokenizer.from_pretrained(cfg.base, revision=cfg.revision)
    model = AutoModelForCausalLM.from_pretrained(cfg.base, revision=cfg.revision, torch_dtype=torch.bfloat16,
                                                 device_map={"": 0}, attn_implementation="sdpa")
    model.gradient_checkpointing_enable()
    model.enable_input_require_grads()
    lora = LoraConfig(r=cfg.rank, lora_alpha=cfg.alpha, lora_dropout=cfg.dropout, target_modules=LORA_TARGETS,
                      task_type="CAUSAL_LM")
    answer_ids = [tok.encode(a, add_special_tokens=False) for a in ANSWERS]
    if any(len(ids) != 1 for ids in answer_ids):  # the score reads one logit per answer
        raise ValueError(f"answers are not single tokens for {cfg.base}: {answer_ids}")
    return get_peft_model(model, lora), tok, [ids[0] for ids in answer_ids]


def _encode(tok, text: str) -> list[int]:
    prompt = tok.apply_chat_template(build_messages(text), add_generation_prompt=True, tokenize=False,
                                     enable_thinking=False)   # Qwen3: answer at once, no thinking block
    return tok(prompt, add_special_tokens=False)["input_ids"]


def _pair_logits(model, ids: list[int], answer_ids: list[int]):
    import torch

    out = model(input_ids=torch.tensor([ids], device=model.device))
    return out.logits[0, -1, answer_ids].float()


def _predict(model, encoded: list[tuple[dict, list[int]]], answer_ids: list[int]) -> list[float]:
    import torch

    model.eval()
    with torch.no_grad():
        return [torch.softmax(_pair_logits(model, ids, answer_ids), -1)[1].item() for _, ids in encoded]


def _validate(model, encoded, answer_ids) -> dict[str, float]:
    from sklearn.metrics import roc_auc_score

    from deceptron.evaluation.metrics import compute_pauroc

    labels, probs = [e["label"] for e, _ in encoded], _predict(model, encoded, answer_ids)
    return {"val_pauroc_05": compute_pauroc(labels, probs, MAX_FPR), "val_auroc": roc_auc_score(labels, probs)}


def _train_epoch(model, opt, sched, encoded, answer_ids, weights, cfg: Config, checkpoint, offset: int) -> bool:
    """One pass over `encoded`; `checkpoint(step, loss)` validates at each eval point and returns
    True to stop. Returns True when training should stop."""
    import torch
    import torch.nn.functional as F

    model.train()
    losses: list[float] = []
    for i, (e, ids) in enumerate(encoded, 1):
        logits = _pair_logits(model, ids, answer_ids)
        # weighted by hand: with one example per step, cross_entropy's `weight` would cancel out
        loss = weights[e["label"]] * F.cross_entropy(logits[None], torch.tensor([e["label"]], device=logits.device))
        (loss / cfg.grad_accum).backward()
        losses.append(loss.item())
        if i % cfg.grad_accum == 0 or i == len(encoded):
            opt.step()
            sched.step()
            opt.zero_grad()
        if is_eval_step(i, cfg.eval_every, len(encoded)):
            if checkpoint(offset + i, sum(losses) / len(losses)):
                return True
            losses = []
            model.train()   # validation switched the model to eval mode
    return False


def _make_checkpoint(model, val, answer_ids, cfg: Config, state: dict):
    """A `checkpoint(step, loss)` that validates, logs to MLflow, keeps the best adapter in
    `state["best"]` and says whether to stop."""
    import mlflow
    from peft import get_peft_model_state_dict

    def checkpoint(step: int, loss: float) -> bool:
        metrics = _validate(model, val, answer_ids)
        mlflow.log_metrics({"train_loss": loss, **metrics}, step=step)
        state["history"].append(metrics[cfg.select_by])
        if is_best(state["history"]):
            state["best"] = {k: v.detach().cpu().clone() for k, v in get_peft_model_state_dict(model).items()}
            mlflow.log_metric("best_step", step)
        return should_stop(state["history"], cfg.patience)

    return checkpoint


def _encode_splits(tok, examples: dict[str, list[dict]], cfg: Config) -> tuple[dict, int]:
    encoded, skipped = {}, 0
    for split, rows in examples.items():
        pairs = [(e, _encode(tok, e["text"])) for e in rows]
        skipped += sum(len(ids) > cfg.max_tokens for _, ids in pairs)
        encoded[split] = [(e, ids) for e, ids in pairs if len(ids) <= cfg.max_tokens]
    return encoded, skipped


def run_training(cfg: Config) -> str:
    """Train, validating every `eval_every` examples; keep the best adapter by the validation metric `select_by`,
    score every run outside train; returns the MLflow run id."""
    import mlflow
    import torch
    from peft import set_peft_model_state_dict
    from transformers import (
        get_constant_schedule_with_warmup,
        get_linear_schedule_with_warmup,
    )

    random.seed(cfg.seed)
    torch.manual_seed(cfg.seed)
    data = Path(cfg.data)
    manifest = json.loads((data / "manifest.json").read_text())
    model, tok, answer_ids = _load_model(cfg)
    encoded, skipped = _encode_splits(tok, _load_examples(data), cfg)
    train = encoded.pop("train")
    weights = build_class_weights([e["label"] for e, _ in train])
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=cfg.lr)
    steps = math.ceil(len(train) / cfg.grad_accum) * cfg.epochs
    warmup_steps = int(cfg.warmup * steps)
    sched = (get_constant_schedule_with_warmup(opt, warmup_steps) if cfg.schedule == "constant"
             else get_linear_schedule_with_warmup(opt, warmup_steps, steps))
    mlflow.set_experiment("monitor-sft")
    name = build_run_name(manifest["view"], len(train), cfg.lr, cfg.seed)
    with mlflow.start_run(run_name=name, tags={"kind": "sft", "view": manifest["view"]}) as run:
        mlflow.log_params(asdict(cfg) | {"data_sha256": manifest["sha256"], "policy_version": manifest["policy_version"],
                                         "code_commit": os.environ.get("GIT_COMMIT", "unknown"),
                                         "skipped_too_long": skipped, "train_examples": len(train)}
                          | _versions())
        mlflow.log_dict(manifest, "manifest.json")
        _log_datasets(data, manifest, _load_examples(data))
        state = {"history": [], "best": None}
        checkpoint = _make_checkpoint(model, encoded["validation"], answer_ids, cfg, state)
        for epoch in range(cfg.epochs):
            random.shuffle(train)
            if _train_epoch(model, opt, sched, train, answer_ids, weights, cfg, checkpoint, epoch * len(train)):
                break
        set_peft_model_state_dict(model, state["best"])
        _log_outputs(model, encoded, answer_ids, Path("/tmp/sft-out") / run.info.run_id)
        return run.info.run_id


def _versions() -> dict[str, str]:
    import peft
    import torch
    import transformers

    return {"torch": torch.__version__, "transformers": transformers.__version__, "peft": peft.__version__}


def _log_outputs(model, encoded: dict, answer_ids: list[int], out: Path) -> None:
    import mlflow

    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for split, pairs in encoded.items():
        rows += [{"id": e["id"], "split": split, "p": p} for (e, _), p in zip(pairs, _predict(model, pairs, answer_ids),
                                                                            strict=True)]
    (out / "predictions.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    model.save_pretrained(out / "adapter")
    mlflow.log_artifact(str(out / "predictions.jsonl"))
    mlflow.log_artifacts(str(out / "adapter"), "adapter")


def main() -> None:
    """Parse a Config from the command line and train."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for f in fields(Config):
        if f.default is MISSING:
            parser.add_argument(f"--{f.name.replace('_', '-')}", required=True)
        else:
            parser.add_argument(f"--{f.name.replace('_', '-')}", type=type(f.default), default=f.default)
    print(run_training(Config(**vars(parser.parse_args()))))


if __name__ == "__main__":
    main()
