"""Which model and endpoint each role uses, and the sampling sent with every call.

Three roles call a model: AGENT (honest and attack runs), TASKS (task generation)
and MONITOR. LLM_* settings are shared; LLM_<ROLE>_* overrides one role, so task
generation or a monitor can run on another model or endpoint than the agents.
Temperature and seed are sent explicitly so a run can be repeated; a provider
that has no seed (Anthropic) simply does not get one.
"""

from types import SimpleNamespace

import pytest

from deceptron.core.llm import AnthropicLLMClient, OpenAILLMClient, make_client, resolve_model

# ---- Constants ----
SETTINGS = ("PROVIDER", "MODEL", "BASE_URL", "API_KEY")
ROLES = ("AGENT", "TASKS", "MONITOR")


# ---- Fixtures ----
@pytest.fixture
def _fixture_env(monkeypatch):
    """No LLM settings from the developer's shell or .env leak into a test."""
    for name in SETTINGS:
        monkeypatch.delenv(f"LLM_{name}", raising=False)
        for role in ROLES:
            monkeypatch.delenv(f"LLM_{role}_{name}", raising=False)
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
    ({}, "AGENT", "default-model"),                                              # nothing set
    ({"LLM_MODEL": "qwen"}, "MONITOR", "qwen"),                                  # every role follows LLM_MODEL
    ({"LLM_MODEL": "qwen", "LLM_MONITOR_MODEL": "llama"}, "MONITOR", "llama"),   # unless set for that role
    ({"LLM_MODEL": "qwen", "LLM_TASKS_MODEL": "claude"}, "TASKS", "claude"),     # task generation on its own
    ({"LLM_MODEL": "qwen", "LLM_TASKS_MODEL": "claude"}, "AGENT", "qwen"),       # agents ignore other roles
    ({"LLM_MODEL": "qwen", "LLM_MONITOR_MODEL": ""}, "MONITOR", "qwen"),         # empty value = not set
])
def test_model_per_role(_fixture_env, env, role, expected):
    # in:  settings, e.g. LLM_MODEL=qwen, LLM_MONITOR_MODEL=llama; role MONITOR
    # out: the model that role uses, e.g. llama
    for name, value in env.items():
        _fixture_env.setenv(name, value)
    assert resolve_model("default-model", role) == expected


def test_role_can_use_its_own_endpoint(_fixture_env):
    # in:  agents on the Anthropic API; LLM_MONITOR_PROVIDER=openai, LLM_MONITOR_BASE_URL=http://judge:9000/v1
    # out: agent and task clients are Anthropic, the monitor client talks to the judge endpoint
    _fixture_env.setenv("LLM_MONITOR_PROVIDER", "openai")
    _fixture_env.setenv("LLM_MONITOR_BASE_URL", "http://judge:9000/v1")
    assert isinstance(make_client("AGENT"), AnthropicLLMClient)
    assert isinstance(make_client("TASKS"), AnthropicLLMClient)
    monitor = make_client("MONITOR")
    assert isinstance(monitor, OpenAILLMClient) and str(monitor._client.base_url).startswith("http://judge:9000")


def test_vllm_provider_needs_no_key(_fixture_env):
    # in:  LLM_PROVIDER=vllm, LLM_BASE_URL=http://localhost:8000/v1, no OPENAI_API_KEY
    # out: an OpenAI-protocol client on that endpoint (vLLM ignores the key)
    _fixture_env.delenv("OPENAI_API_KEY")
    _fixture_env.setenv("LLM_PROVIDER", "vllm")
    _fixture_env.setenv("LLM_BASE_URL", "http://localhost:8000/v1")
    client = make_client("AGENT")
    assert isinstance(client, OpenAILLMClient) and str(client._client.base_url).startswith("http://localhost:8000")


def test_unknown_provider_is_refused(_fixture_env):
    # in:  a typo in the provider, e.g. LLM_PROVIDER=vlm
    # out: ValueError, instead of silently sending the calls to the Anthropic API
    _fixture_env.setenv("LLM_PROVIDER", "vlm")
    with pytest.raises(ValueError):
        make_client("AGENT")


def test_unknown_role_is_refused(_fixture_env):
    # in:  a typo in the role, e.g. "MONITORS"
    # out: ValueError, instead of silently using the shared settings
    with pytest.raises(ValueError):
        make_client("MONITORS")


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
