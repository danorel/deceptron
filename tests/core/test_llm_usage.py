"""Every LLM call reports what it cost: wall-clock seconds and tokens in / out.
Benchmarks of agent runs, task generation and monitors add these up per item.
"""

from types import SimpleNamespace

from deceptron.core.llm import LLMClient, LLMResponse, OpenAILLMClient

# ---- Fixtures ----


def _fixture_oai_response(prompt: int, completion: int) -> SimpleNamespace:
    """An OpenAI-style chat completion with one text answer and token usage."""
    message = SimpleNamespace(content="done", tool_calls=None)
    return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason="stop")],
                           usage=SimpleNamespace(prompt_tokens=prompt, completion_tokens=completion))


class _FixtureClient(LLMClient):
    """Provider stub that answers instantly with fixed token counts."""

    def _call(self, model, system, messages, tools, max_tokens, sampling):
        return LLMResponse(content=[], stop_reason="end_turn", usage={"input_tokens": 120, "output_tokens": 30})


# ---- Tokens: read from the provider's response ----
def test_openai_usage_is_read():
    # in:  a vLLM / OpenAI response with 1,500 prompt and 200 completion tokens
    # out: usage {"input_tokens": 1500, "output_tokens": 200}
    got = OpenAILLMClient._from_oai_response(_fixture_oai_response(1500, 200))
    assert got.usage == {"input_tokens": 1500, "output_tokens": 200}


# ---- Time: every chat() call is timed ----
def test_chat_records_seconds():
    # in:  one call through chat()
    # out: the provider's token counts plus a non-negative "seconds"
    usage = _FixtureClient().chat("m", "sys", [{"role": "user", "content": "hi"}]).usage
    assert usage["input_tokens"] == 120 and usage["output_tokens"] == 30 and usage["seconds"] >= 0
