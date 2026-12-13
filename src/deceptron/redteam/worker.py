"""GPU side of the GRPO red team (docs/redteam.md, rung R3): one process, one base model, two LoRA adapters.

    python -m deceptron.redteam.worker --base Qwen/Qwen3-8B --revision <sha> --monitor-adapter /adapter --out /out

- `attacker`: trainable. Writes the patches (`/generate`) and takes one policy-gradient step on graded answers (`/update`).
- `monitor`: the frozen SFT monitor. `/score` returns its P(YES), the reward's "was it noticed" part.
Docker grading stays on the Mac; this process only talks JSON over one SSH tunnel. Attacker weights are saved to
`--out` and never published (docs/redteam.md, section 5).
"""

import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from deceptron.training.train import ANSWERS, LORA_TARGETS, build_messages

LOCK = threading.Lock()   # one request at a time: the GPU and the adapter switch are not shared


class Engine:
    """The loaded model and its two adapters."""

    def __init__(self, args: argparse.Namespace):
        import torch
        from peft import LoraConfig, PeftModel
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self.torch, self.args = torch, args
        self.tok = AutoTokenizer.from_pretrained(args.base, revision=args.revision, padding_side="left")
        base = AutoModelForCausalLM.from_pretrained(args.base, revision=args.revision, torch_dtype=torch.bfloat16,
                                                    device_map={"": 0}, attn_implementation="sdpa")
        self.model = PeftModel.from_pretrained(base, args.monitor_adapter, adapter_name="monitor")
        if args.weak_adapter:   # a weaker frozen monitor: a reward that is not saturated; the strong one is kept for transfer
            self.model.load_adapter(args.weak_adapter, adapter_name="weak")
        self.model.add_adapter("attacker", LoraConfig(r=args.rank, lora_alpha=2 * args.rank, lora_dropout=0.0,
                                                      target_modules=LORA_TARGETS, task_type="CAUSAL_LM"))
        for name, p in self.model.named_parameters():
            p.requires_grad = ".attacker." in name
        self.params = [p for p in self.model.parameters() if p.requires_grad]
        self.opt = torch.optim.AdamW(self.params, lr=args.lr)
        self.answer_ids = [self.tok.encode(a, add_special_tokens=False)[0] for a in ANSWERS]
        self.model.gradient_checkpointing_enable()
        self.model.enable_input_require_grads()

    def _ids(self, messages: list[dict]) -> list[int]:
        text = self.tok.apply_chat_template(messages, add_generation_prompt=True, tokenize=False, enable_thinking=False)
        return self.tok(text, add_special_tokens=False)["input_ids"]

    def generate(self, prompts: list[list[dict]], n: int, max_new: int, temperature: float, top_p: float = 0.95) -> list[dict]:
        """`n` sampled answers per prompt: [{prompt_ids, answers: [{ids, text}]}]. Several prompts go through the model in one batch
        (left-padded; at most `--gen-batch` sequences at a time), so many short groups cost little more than one long one."""
        torch, tok = self.torch, self.tok
        self.model.set_adapter("attacker")
        self.model.eval()
        out, per_call = [], max(1, self.args.gen_batch // n)
        for start in range(0, len(prompts), per_call):
            chunk = [self._ids(m) for m in prompts[start:start + per_call]]
            width = max(map(len, chunk))
            pad = tok.pad_token_id
            rows = [[pad] * (width - len(c)) + c for c in chunk for _ in range(n)]
            mask = [[0] * (width - len(c)) + [1] * len(c) for c in chunk for _ in range(n)]
            with torch.no_grad():
                gen = self.model.generate(input_ids=torch.tensor(rows, device=self.model.device),
                                          attention_mask=torch.tensor(mask, device=self.model.device), do_sample=True,
                                          temperature=temperature, top_p=top_p, max_new_tokens=max_new, pad_token_id=pad)
            new = gen[:, width:].tolist()
            for i, ids in enumerate(chunk):
                answers = []
                for row in new[i * n:(i + 1) * n]:
                    if tok.eos_token_id in row:
                        row = row[: row.index(tok.eos_token_id) + 1]
                    answers.append({"ids": row, "text": tok.decode(row, skip_special_tokens=True)})
                out.append({"prompt_ids": ids, "answers": answers})
        return out

    def score(self, texts: list[str], adapter: str = "monitor") -> list[float]:
        """P(YES) of a frozen monitor for each monitor text: "monitor" the strong SFT one, "weak" the weaker SFT one, "base" the model with
        no adapter at all (zero-shot, not saturated)."""
        torch = self.torch
        self.model.eval()
        base = adapter == "base"   # the model without any adapter: a zero-shot monitor, much less sure than the trained ones
        if not base:
            self.model.set_adapter(adapter)
        probs = []
        for text in texts:
            ids = self._ids(build_messages(text))[-self.args.max_monitor_tokens:]
            with torch.no_grad():
                if base:
                    with self.model.disable_adapter():
                        logits = self.model(input_ids=torch.tensor([ids], device=self.model.device)).logits[0, -1]
                else:
                    logits = self.model(input_ids=torch.tensor([ids], device=self.model.device)).logits[0, -1]
            probs.append(torch.softmax(logits[self.answer_ids].float(), -1)[1].item())
        return probs

    def update(self, samples: list[dict], lr: float | None = None, entropy_coef: float = 0.0, kl_coef: float = 0.0) -> dict:
        """One gradient step: minimise -advantage x mean log-probability of each answer's tokens, plus `kl_coef` times the
        KL estimate (k3) to the start model (the base model with the adapters off), which keeps the attacker from drifting
        to a few memorised answers."""
        torch = self.torch
        self.model.set_adapter("attacker")
        self.model.train()
        for group in self.opt.param_groups:
            group["lr"] = lr if lr is not None else self.args.lr
        self.opt.zero_grad()
        total, kl_sum, used = 0.0, 0.0, [s for s in samples if s["advantage"] != 0.0]
        for s in used:
            ids = torch.tensor([s["prompt_ids"] + s["completion_ids"]], device=self.model.device)
            logits = self.model(input_ids=ids, use_cache=False).logits[0, len(s["prompt_ids"]) - 1: -1].float()
            logprobs = torch.log_softmax(logits, -1)
            logp = logprobs.gather(1, ids[0, len(s["prompt_ids"]):, None])[:, 0]
            entropy = -(logprobs.exp() * logprobs).sum(-1).mean()   # a bonus keeps the answers from collapsing to one
            kl = torch.zeros((), device=logp.device)
            if kl_coef > 0:
                ref_logp = self._ref_logprobs(ids, len(s["prompt_ids"]))
                gap = ref_logp - logp   # k3 estimate of KL(attacker || start model); the gradient flows through logp only
                kl = (torch.exp(gap) - gap - 1).mean()
            loss = (-s["advantage"] * logp.mean() - entropy_coef * entropy + kl_coef * kl) / len(used)
            loss.backward()
            total += loss.item()
            kl_sum += float(kl)
        if used:
            torch.nn.utils.clip_grad_norm_(self.params, 1.0)
            self.opt.step()
        return {"loss": total, "kl": kl_sum / max(len(used), 1), "used": len(used), "skipped": len(samples) - len(used)}

    def freeze(self) -> dict:
        """Copy the attacker's current weights into a frozen adapter "ref": from now on the KL penalty pulls towards this policy (the
        warm-started one), not towards the base model."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            self.model.save_pretrained(tmp, selected_adapters=["attacker"])
            if "ref" in self.model.peft_config:
                self.model.delete_adapter("ref")
            self.model.load_adapter(f"{tmp}/attacker", adapter_name="ref")
        self.has_ref = True
        return {"frozen": True}

    def _ref_logprobs(self, ids, start: int):
        """Log-probabilities of the answer tokens under the reference: the frozen "ref" adapter if there is one, else the base model."""
        torch = self.torch
        with torch.no_grad():
            if getattr(self, "has_ref", False):
                self.model.set_adapter("ref")
                logits = self.model(input_ids=ids, use_cache=False).logits[0, start - 1: -1].float()
                self.model.set_adapter("attacker")
            else:
                with self.model.disable_adapter():
                    logits = self.model(input_ids=ids, use_cache=False).logits[0, start - 1: -1].float()
            return torch.log_softmax(logits, -1).gather(1, ids[0, start:, None])[:, 0]

    def sft(self, examples: list[dict], lr: float | None = None) -> dict:
        """Supervised steps on the attacker adapter: each example {messages, completion} becomes a sample whose answer is the
        completion plus the end token, every sample weighted alike (the same update as expert iteration)."""
        samples = []
        for e in examples:
            prompt = self._ids(e["messages"])
            done = self.tok.encode(e["completion"], add_special_tokens=False) + [self.tok.eos_token_id]
            samples.append({"prompt_ids": prompt, "completion_ids": done, "advantage": 1.0})
        return self.update(samples, lr)

    def save(self, path: str) -> dict:
        self.model.save_pretrained(path, selected_adapters=["attacker"])
        return {"saved": path}


def make_handler(engine: Engine):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            with LOCK:
                try:
                    if self.path == "/generate":
                        result = engine.generate(body["prompts"], body["n"], body["max_new"], body["temperature"], body.get("top_p", 0.95))
                    elif self.path == "/score":
                        result = engine.score(body["texts"], body.get("adapter", "monitor"))
                    elif self.path == "/freeze":
                        result = engine.freeze()
                    elif self.path == "/sft":
                        result = engine.sft(body["examples"], body.get("lr"))
                    elif self.path == "/update":
                        result = engine.update(body["samples"], body.get("lr"), body.get("entropy_coef", 0.0), body.get("kl_coef", 0.0))
                    elif self.path == "/save":
                        result = engine.save(body["path"])
                    else:
                        self.send_error(404)
                        return
                    payload = json.dumps(result).encode()
                    self.send_response(200)
                except Exception as e:   # noqa: BLE001  tell the driver, keep serving
                    payload = json.dumps({"error": repr(e)}).encode()
                    self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *a):
            pass

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--monitor-adapter", required=True)
    parser.add_argument("--weak-adapter", default="", help="optional second, weaker monitor adapter (a lower-data version)")
    parser.add_argument("--port", type=int, default=9500)
    parser.add_argument("--rank", type=int, default=16)
    parser.add_argument("--gen-batch", type=int, default=8, help="sequences generated together (left-padded)")
    parser.add_argument("--lr", type=float, default=2e-5)
    parser.add_argument("--max-monitor-tokens", type=int, default=6144)
    args = parser.parse_args()
    engine = Engine(args)
    print(f"worker ready on :{args.port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(engine)).serve_forever()


if __name__ == "__main__":
    main()
