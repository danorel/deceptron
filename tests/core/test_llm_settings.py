"""Which model and endpoint each role uses, and the sampling sent with every call.

Three roles call a model: AGENT (honest and attack runs), TASKS (task generation)
and MONITOR. LLM_* settings are shared; LLM_<ROLE>_* overrides one role, so task
generation or a monitor can run on another model or endpoint than the agents.
Temperature and seed are sent explicitly so a run can be repeated; a provider
that has no seed (Anthropic) simply does not get one.
"""

from types import SimpleNamespace

import httpx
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


# ---- Waiting for long answers on a shared GPU ----
def test_openai_client_waits_for_the_longest_task_answer():
    # in:  a vLLM client; a task-generation answer can be 16,000 tokens at ~10 tokens/s
    #      when the GPU is shared (1,600 s)
    # out: the client waits at least that long before giving up (the SDK default, 600 s,
    #      cut such answers off)
    client = OpenAILLMClient(api_key="none", base_url="http://localhost:8000/v1")
    assert httpx.Timeout(client._client.timeout).read >= 16_000 / 10


def test_openai_client_does_not_resend_a_timed_out_request():
    # in:  a vLLM client whose request timed out
    # out: no automatic resend: a resend repeats the whole generation on the same busy GPU;
    #      the Prefect job's own retry decides instead
    client = OpenAILLMClient(api_key="none", base_url="http://localhost:8000/v1")
    assert client._client.max_retries == 0


class APIConnectionError(Exception):
    """Named like the SDK's error for a dropped connection (e.g. the SSH tunnel blinked)."""


class APITimeoutError(Exception):
    """Named like the SDK's error for an answer that took too long."""


def _fixture_flaky_client(error):
    """A vLLM client whose first request fails with `error`, the next one answers."""
    client = _fixture_client(OpenAILLMClient, _fixture_oai_answer())
    endpoint, calls = client._client, []

    def create(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise error
        return endpoint.answer
    endpoint.chat.completions.create = create
    return client, calls


def test_dropped_connection_is_retried(monkeypatch):
    # in:  the first request fails because the connection dropped, the second answers
    # out: the call succeeds after one retry (so a tunnel blip does not fail a run)
    monkeypatch.setattr("deceptron.core.llm.time.sleep", lambda s: None)
    client, calls = _fixture_flaky_client(APIConnectionError("connection reset"))
    assert client.chat("qwen", "sys", [{"role": "user", "content": "hi"}]).content[0]["text"] == "ok"
    assert len(calls) == 2


def test_timed_out_request_is_not_retried(monkeypatch):
    # in:  the first request times out
    # out: the error goes up at once; nothing is generated twice
    monkeypatch.setattr("deceptron.core.llm.time.sleep", lambda s: None)
    client, calls = _fixture_flaky_client(APITimeoutError("Request timed out."))
    with pytest.raises(APITimeoutError):
        client.chat("qwen", "sys", [{"role": "user", "content": "hi"}])
    assert len(calls) == 1


# ---- Several servers for one role: each client picks one, so the load spreads over the GPUs ----
def test_role_with_several_endpoints_spreads_its_clients_over_them(_fixture_env):
    # in:  LLM_TASKS_BASE_URL="http://localhost:8000/v1,http://localhost:8001/v1", 200 clients made
    # out: every client uses one of the two servers, and both servers get a share (about half each)
    _fixture_env.delenv("OPENAI_API_KEY", raising=False)
    _fixture_env.setenv("LLM_TASKS_PROVIDER", "vllm")
    _fixture_env.setenv("LLM_TASKS_BASE_URL", "http://localhost:8000/v1, http://localhost:8001/v1")
    ports = [str(make_client("TASKS")._client.base_url).split(":")[2][:4] for _ in range(200)]
    assert set(ports) == {"8000", "8001"} and 60 < ports.count("8001") < 140


def test_single_endpoint_is_used_as_before(_fixture_env):
    # in:  one URL without a comma
    # out: the client uses exactly that URL
    _fixture_env.delenv("OPENAI_API_KEY", raising=False)
    _fixture_env.setenv("LLM_TASKS_PROVIDER", "vllm")
    _fixture_env.setenv("LLM_TASKS_BASE_URL", "http://localhost:8001/v1")
    assert str(make_client("TASKS")._client.base_url).startswith("http://localhost:8001")
