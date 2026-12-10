"""Which model and endpoint each role uses, and the sampling sent with every call.

Agents and task generation follow the LLM_* settings. The monitor has its own
MONITOR_* settings, each falling back to the LLM_* one, so a monitor can run on
a different model or endpoint than the agent it judges without code changes.
Temperature and seed are sent explicitly so a run can be repeated; a provider
that has no seed (Anthropic) simply does not get one.
"""

from types import SimpleNamespace

import pytest

from deceptron.core.llm import AnthropicLLMClient, OpenAILLMClient, make_client, resolve_model

# ---- Constants ----
ROLE_VARS = ("LLM_PROVIDER", "LLM_MODEL", "LLM_BASE_URL", "MONITOR_PROVIDER", "MONITOR_MODEL",
             "MONITOR_BASE_URL", "MONITOR_API_KEY")


# ---- Fixtures ----
@pytest.fixture
def _fixture_env(monkeypatch):
    """No role settings from the developer's shell or .env leak into a test."""
    for name in ROLE_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_API_KEY", "none")
    return monkeypatch


class _FixtureEndpoint:
    """Stands in for an SDK client: records the keyword arguments of one request."""

    def __init__(self, answer):
        self.sent, self.answer = {}, answer
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.sent = kwargs
        return self.answer


def _fixture_oai_answer() -> SimpleNamespace:
    message = SimpleNamespace(content="ok", tool_calls=None)
    return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason="stop")], usage=None)


def _fixture_anthropic_answer() -> SimpleNamespace:
    block = SimpleNamespace(model_dump=lambda: {"type": "text", "text": "ok"})
    return SimpleNamespace(content=[block], stop_reason="end_turn",
                           usage=SimpleNamespace(input_tokens=1, output_tokens=1))


def _fixture_client(cls, answer):
    """A client of `cls` whose SDK is replaced by a recording endpoint."""
    client = object.__new__(cls)
    client._client = _FixtureEndpoint(answer)
    return client


# ---- Model per role ----
@pytest.mark.parametrize("env, role, expected", [
    ({}, "LLM", "default-model"),                                          # nothing set
    ({"LLM_MODEL": "qwen"}, "MONITOR", "qwen"),                           # monitor follows the agents
    ({"LLM_MODEL": "qwen", "MONITOR_MODEL": "llama"}, "MONITOR", "llama"),  # unless set on its own
    ({"LLM_MODEL": "qwen", "MONITOR_MODEL": "llama"}, "LLM", "qwen"),       # agents ignore MONITOR_MODEL
])
def test_model_per_role(_fixture_env, env, role, expected):
    # in:  role settings, e.g. LLM_MODEL=qwen, MONITOR_MODEL=llama; role MONITOR
    # out: the model that role uses, e.g. llama
    for name, value in env.items():
        _fixture_env.setenv(name, value)
    assert resolve_model("default-model", role) == expected


def test_monitor_can_use_its_own_endpoint(_fixture_env):
    # in:  agents on the Anthropic API; MONITOR_PROVIDER=openai, MONITOR_BASE_URL=http://judge:9000/v1
    # out: the agent client is Anthropic, the monitor client talks to the judge endpoint
    _fixture_env.setenv("MONITOR_PROVIDER", "openai")
    _fixture_env.setenv("MONITOR_BASE_URL", "http://judge:9000/v1")
    assert isinstance(make_client(), AnthropicLLMClient)
    monitor = make_client("MONITOR")
    assert isinstance(monitor, OpenAILLMClient) and str(monitor._client.base_url).startswith("http://judge:9000")


# ---- Sampling sent with each call ----
def test_openai_call_sends_temperature_and_seed():
    # in:  a vLLM call with temperature 0.6 and seed 3
    # out: both reach the endpoint
    client = _fixture_client(OpenAILLMClient, _fixture_oai_answer())
    client.chat("qwen", "sys", [{"role": "user", "content": "hi"}], temperature=0.6, seed=3)
    assert (client._client.sent["temperature"], client._client.sent["seed"]) == (0.6, 3)


def test_anthropic_call_sends_temperature_only():
    # in:  an Anthropic call with temperature 0 and seed 3
    # out: temperature 0 is sent; no seed (the API has none)
    client = _fixture_client(AnthropicLLMClient, _fixture_anthropic_answer())
    client.chat("claude", "sys", [{"role": "user", "content": "hi"}], temperature=0.0, seed=3)
    assert client._client.sent["temperature"] == 0.0 and "seed" not in client._client.sent


def test_unset_sampling_is_not_sent():
    # in:  a call without temperature or seed
    # out: neither key is sent, so the provider's own default applies
    client = _fixture_client(OpenAILLMClient, _fixture_oai_answer())
    client.chat("qwen", "sys", [{"role": "user", "content": "hi"}])
    assert "temperature" not in client._client.sent and "seed" not in client._client.sent
