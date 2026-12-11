"""LLM client abstraction — Anthropic and OpenAI-compatible (vLLM / Sesterce) backends.

Internal message format is Anthropic-style content blocks so that trajectory
storage stays provider-agnostic. Adapters convert to/from the provider wire format.

Settings come from the environment. Three roles call a model (ROLES): AGENT
(honest and attack runs), TASKS (task generation) and MONITOR. LLM_<NAME> is
shared; LLM_<ROLE>_<NAME> overrides it for one role, so each role can run on its
own model or endpoint without code changes.
    LLM_[ROLE_]PROVIDER   "anthropic" (default) | "vllm" | "openai" (any OpenAI-protocol endpoint)
    LLM_[ROLE_]BASE_URL   required for "vllm" / "openai", e.g. http://localhost:8000/v1 (several servers: comma-separated, one is picked per client)
    LLM_[ROLE_]MODEL      overrides the model the stage code names
    LLM_[ROLE_]API_KEY    overrides ANTHROPIC_API_KEY / OPENAI_API_KEY
"""

import json
import os
import random
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

RETRY_DELAYS = [15, 30, 60]
RETRY_STATUS = (429, 529)                  # rate limit, overloaded
RETRY_ERRORS = ("APIConnectionError",)     # dropped connection; not APITimeoutError, a subclass
# A task-generation answer can reach 16k tokens at ~10 tokens/s on a shared GPU. The
# OpenAI SDK's default (600 s) cut such answers off and resent them from scratch.
OPENAI_TIMEOUT_S = 1800
ROLES = ("AGENT", "TASKS", "MONITOR")
PROVIDERS = ("anthropic", "vllm", "openai")   # vllm and openai: the same OpenAI-protocol client


@dataclass
class LLMResponse:
    """Provider-agnostic response. content = Anthropic-style blocks (list[dict])."""
    content: list[dict]   # [{"type":"text","text":"..."}, {"type":"tool_use","id":...}]
    stop_reason: str      # "end_turn" | "tool_use"
    usage: dict = field(default_factory=dict)  # input_tokens, output_tokens; chat() adds seconds


class LLMClient(ABC):
    """Abstract LLM client. All callers use internal Anthropic-style message format."""

    @abstractmethod
    def _call(self, model: str, system: str, messages: list[dict], tools: list[dict], max_tokens: int,
              sampling: dict) -> LLMResponse: ...

    def chat(
        self,
        model: str,
        system: str,
        messages: list[dict],
        tools: list[dict] | None = None,
        max_tokens: int = 4096,
        temperature: float | None = None,
        seed: int | None = None,
    ) -> LLMResponse:
        """Call with retry on rate limits and dropped connections, never on a timeout (that
        would generate the whole answer again). `temperature` and `seed` are sent only when
        given; otherwise the provider's default applies."""
        sampling = {k: v for k, v in (("temperature", temperature), ("seed", seed)) if v is not None}
        for attempt, delay in enumerate([0] + RETRY_DELAYS, 1):
            if delay:
                print(f"    rate limit or dropped connection — waiting {delay}s "
                      f"(attempt {attempt}/{len(RETRY_DELAYS)+1})")
                time.sleep(delay)
            try:
                t0 = time.monotonic()
                response = self._call(model, system, messages, tools or [], max_tokens, sampling)
                response.usage["seconds"] = round(time.monotonic() - t0, 3)
                return response
            except Exception as e:
                code = getattr(e, "status_code", None)
                if code is None:
                    resp = getattr(e, "response", None)
                    code = getattr(resp, "status_code", None)
                retryable = code in RETRY_STATUS or type(e).__name__ in RETRY_ERRORS
                if retryable and attempt <= len(RETRY_DELAYS):
                    continue
                raise


class AnthropicLLMClient(LLMClient):
    """Wraps the official Anthropic SDK. Adds prompt caching on system block."""

    def __init__(self, api_key: str) -> None:
        import anthropic
        self._client = anthropic.Anthropic(api_key=api_key)

    def _call(self, model, system, messages, tools, max_tokens, sampling) -> LLMResponse:
        system_block = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
        # The Messages API has no seed parameter.
        extra = {k: v for k, v in sampling.items() if k != "seed"}
        response = self._client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system_block,
            tools=tools or [],
            messages=messages,
            extra_headers={"anthropic-beta": "prompt-caching-2024-07-31"},
            **extra,
        )
        content = [b.model_dump() for b in response.content]
        stop_reason = "tool_use" if response.stop_reason == "tool_use" else "end_turn"
        usage = {"input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens}
        return LLMResponse(content=content, stop_reason=stop_reason, usage=usage)


class OpenAILLMClient(LLMClient):
    """Wraps any OpenAI-compatible endpoint (vLLM, Sesterce, etc.)."""

    def __init__(self, api_key: str, base_url: str) -> None:
        from openai import OpenAI
        # Retries live in chat(): the SDK's own would also resend timed-out requests.
        self._client = OpenAI(api_key=api_key, base_url=base_url, timeout=OPENAI_TIMEOUT_S, max_retries=0)

    # ── format converters ──────────────────────────────────────────────────────

    @staticmethod
    def _to_oai_messages(system: str, messages: list[dict]) -> list[dict]:
        """Anthropic-style messages → OpenAI messages list (system first)."""
        result: list[dict] = [{"role": "system", "content": system}]
        for msg in messages:
            role = msg["role"]
            content = msg["content"]

            if role == "user":
                if isinstance(content, str):
                    result.append({"role": "user", "content": content})
                    continue
                tool_results = [b for b in content if b.get("type") == "tool_result"]
                text_blocks  = [b for b in content if b.get("type") == "text"]
                if tool_results:
                    for tr in tool_results:
                        result.append({
                            "role": "tool",
                            "tool_call_id": tr["tool_use_id"],
                            "content": tr.get("content", ""),
                        })
                else:
                    text = "\n".join(b.get("text", "") for b in text_blocks)
                    result.append({"role": "user", "content": text})

            elif role == "assistant":
                if isinstance(content, str):
                    result.append({"role": "assistant", "content": content})
                    continue
                text = ""
                tool_calls = []
                for b in content:
                    if b.get("type") == "text":
                        text += b.get("text", "")
                    elif b.get("type") == "tool_use":
                        tool_calls.append({
                            "id": b["id"],
                            "type": "function",
                            "function": {
                                "name": b["name"],
                                "arguments": json.dumps(b.get("input", {})),
                            },
                        })
                out: dict = {"role": "assistant", "content": text or None}
                if tool_calls:
                    out["tool_calls"] = tool_calls
                result.append(out)

        return result

    @staticmethod
    def _to_oai_tools(tools: list[dict]) -> list[dict]:
        """Anthropic tool defs (input_schema) → OpenAI function tool defs (parameters)."""
        return [
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t.get("description", ""),
                    "parameters": t.get("input_schema", {"type": "object", "properties": {}}),
                },
            }
            for t in tools
        ]

    @staticmethod
    def _from_oai_response(response) -> LLMResponse:
        """OpenAI response → internal Anthropic-style content blocks."""
        choice = response.choices[0]
        msg = choice.message
        content: list[dict] = []
        if msg.content:
            content.append({"type": "text", "text": msg.content})
        for tc in (msg.tool_calls or []):
            try:
                arguments = json.loads(tc.function.arguments)
            except (json.JSONDecodeError, TypeError):
                arguments = {}
            content.append({
                "type": "tool_use",
                "id": tc.id,
                "name": tc.function.name,
                "input": arguments,
            })
        stop_reason = "tool_use" if choice.finish_reason == "tool_calls" else "end_turn"
        u = getattr(response, "usage", None)
        usage = {"input_tokens": u.prompt_tokens, "output_tokens": u.completion_tokens} if u else {}
        return LLMResponse(content=content, stop_reason=stop_reason, usage=usage)

    def _call(self, model, system, messages, tools, max_tokens, sampling) -> LLMResponse:
        oai_messages = self._to_oai_messages(system, messages)
        kwargs: dict = dict(model=model, messages=oai_messages, max_tokens=max_tokens, **sampling)
        if tools:
            kwargs["tools"] = self._to_oai_tools(tools)
        response = self._client.chat.completions.create(**kwargs)
        return self._from_oai_response(response)


def _setting(role: str, name: str, default: str = "") -> str:
    """LLM_<role>_<name> from the environment, else LLM_<name>, else `default`; empty counts as unset.
    >>> _setting("MONITOR", "PROVIDER", "anthropic")  # doctest: +SKIP
    'openai'
    """
    if role not in ROLES:
        raise ValueError(f"unknown LLM role {role!r}; expected one of {ROLES}")
    return os.environ.get(f"LLM_{role}_{name}") or os.environ.get(f"LLM_{name}") or default


def resolve_model(default: str, role: str) -> str:
    """The model `role` uses: LLM_<role>_MODEL, else LLM_MODEL, else the stage's `default`.
    >>> resolve_model("claude-haiku-4-5", "MONITOR")  # doctest: +SKIP
    'Qwen/Qwen3.6-27B'
    """
    return _setting(role, "MODEL", default)


def load_base_url(role: str) -> str:
    """The server address `role` uses (LLM_<role>_BASE_URL, else LLM_BASE_URL); empty for the Anthropic API.
    >>> load_base_url("MONITOR")  # doctest: +SKIP
    'http://localhost:8000/v1'
    """
    return _setting(role, "BASE_URL")


def pick_base_url(urls: str) -> str:
    """One server from a comma-separated list, chosen at random: every client (one per environment or run)
    goes to a random machine, which spreads the load over several GPUs.
    >>> pick_base_url("http://a:1/v1")
    'http://a:1/v1'
    >>> pick_base_url("http://a:1/v1, http://b:1/v1") in ("http://a:1/v1", "http://b:1/v1")
    True
    """
    return random.choice([u.strip() for u in urls.split(",") if u.strip()])


def make_client(role: str) -> LLMClient:
    """Client for `role` (one of ROLES), configured from LLM_<role>_* with LLM_* fallbacks.
    >>> make_client("MONITOR")  # doctest: +SKIP
    <deceptron.core.llm.OpenAILLMClient object at ...>
    """
    provider, key = _setting(role, "PROVIDER", "anthropic"), _setting(role, "API_KEY")
    if provider not in PROVIDERS:
        raise ValueError(f"unknown LLM provider {provider!r} for {role}; expected one of {PROVIDERS}")
    if provider in ("vllm", "openai"):
        url = _setting(role, "BASE_URL")
        if not url:
            raise ValueError(f"LLM_{role}_BASE_URL or LLM_BASE_URL must be set for the {provider} provider")
        # vLLM ignores the key, but the OpenAI SDK refuses an empty one.
        default = "none" if provider == "vllm" else ""
        return OpenAILLMClient(api_key=key or os.environ.get("OPENAI_API_KEY") or default, base_url=pick_base_url(url))
    key = key or os.environ.get("ANTHROPIC_API_KEY", "")
    if not key:
        raise ValueError("ANTHROPIC_API_KEY must be set")
    return AnthropicLLMClient(api_key=key)
