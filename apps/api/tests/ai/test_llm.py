"""The LLM wrapper, against a fake Anthropic client (no network, no API key)."""

import logging
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx2
import pytest

from app.ai.llm import (
    FALLBACK_BETA,
    LLMClient,
    LLMError,
    LLMNotConfiguredError,
    LLMRefusalError,
    LLMRequestError,
    LLMTruncatedError,
    LLMUnavailableError,
    LLMValidationError,
    get_llm,
)
from app.ai.prompts import Prompt
from app.ai.schemas import StructuredOutput
from app.core.errors import TooManyRequestsError

_REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


class Contact(StructuredOutput):
    name: str
    years_experience: int


def reply(
    text: str,
    *,
    stop_reason: str = "end_turn",
    model: str = "claude-opus-5",
    stop_details: Any = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text=text),
        ],
        model=model,
        stop_reason=stop_reason,
        stop_details=stop_details,
        usage=SimpleNamespace(
            input_tokens=120,
            output_tokens=45,
            cache_read_input_tokens=None,
            cache_creation_input_tokens=0,
        ),
        _request_id="req_test123",
    )


def status_error(cls: type[anthropic.APIStatusError], code: int) -> anthropic.APIStatusError:
    return cls("error", response=httpx2.Response(code, request=_REQUEST), body=None)


class FakeAnthropic:
    """Records calls and replays queued responses (or raises queued exceptions)."""

    def __init__(self, *responses: Any) -> None:
        self.queue = list(responses)
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.messages = self._api("messages")
        self.beta = SimpleNamespace(messages=self._api("beta.messages"))

    def _api(self, label: str) -> SimpleNamespace:
        def create(**params: Any) -> Any:
            self.calls.append((label, params))
            result = self.queue.pop(0)
            if isinstance(result, Exception):
                raise result
            return result

        return SimpleNamespace(create=create)


def test_complete_returns_text_usage_and_logs_the_call(caplog):
    fake = FakeAnthropic(reply("Hello there"))
    llm = LLMClient(fake, model="claude-opus-5")
    with caplog.at_level(logging.INFO, logger="app.ai.llm"):
        result = llm.complete("Say hello", system="Be brief.", name="greeting@v1")
    assert result.text == "Hello there"
    assert result.usage.input_tokens == 120
    assert result.usage.output_tokens == 45
    assert result.usage.cache_read_input_tokens == 0
    assert result.request_id == "req_test123"
    log = caplog.records[-1].getMessage()
    for fragment in ("name=greeting@v1", "input_tokens=120", "output_tokens=45", "req_test123"):
        assert fragment in log


def test_ai_quota_blocks_provider_call(monkeypatch):
    monkeypatch.setattr("app.modules.billing.usage.ai_call_allowed", lambda *_: False)
    fake = FakeAnthropic(reply("should not be sent"))
    with pytest.raises(TooManyRequestsError):
        LLMClient(fake, model="claude-haiku-4-5").complete("hi")
    assert fake.calls == []


def test_opus_5_uses_server_side_refusal_fallbacks():
    fake = FakeAnthropic(reply("ok"))
    LLMClient(fake, model="claude-opus-5").complete("hi")
    api, params = fake.calls[0]
    assert api == "beta.messages"
    assert params["betas"] == [FALLBACK_BETA]
    assert params["fallbacks"] == "default"
    assert params["messages"] == [{"role": "user", "content": "hi"}]


def test_other_models_and_disabled_fallback_use_the_plain_api():
    fake = FakeAnthropic(reply("ok", model="claude-haiku-4-5"), reply("ok"))
    LLMClient(fake, model="claude-haiku-4-5").complete("hi")
    LLMClient(fake, model="claude-opus-5", refusal_fallback=False).complete("hi")
    for api, params in fake.calls:
        assert api == "messages"
        assert "fallbacks" not in params


def test_structured_returns_a_validated_model_and_sends_the_schema():
    fake = FakeAnthropic(reply('{"name": "Ana", "years_experience": 6}'))
    prompt = Prompt(name="contact_extract", version=2, text="Extract the contact.")
    result = LLMClient(fake, model="claude-opus-5").structured(
        Contact, "Ana, 6 years of Java", system=prompt, effort="low"
    )
    assert result.output == Contact(name="Ana", years_experience=6)
    _, params = fake.calls[0]
    assert params["system"] == "Extract the contact."
    output_config = params["output_config"]
    assert output_config["effort"] == "low"
    assert output_config["format"]["type"] == "json_schema"
    schema = output_config["format"]["schema"]
    assert set(schema["properties"]) == {"name", "years_experience"}
    assert schema["additionalProperties"] is False


def test_structured_retries_once_on_invalid_output_then_gives_up():
    good = reply('{"name": "Ana", "years_experience": 6}')
    fake = FakeAnthropic(reply('{"name": "Ana"}'), good)
    result = LLMClient(fake, model="claude-opus-5").structured(Contact, "x")
    assert result.output.years_experience == 6
    assert len(fake.calls) == 2

    bad = FakeAnthropic(reply("not json"), reply('{"name": "Ana", "extra": 1}'))
    with pytest.raises(LLMValidationError):
        LLMClient(bad, model="claude-opus-5").structured(Contact, "x")
    assert len(bad.calls) == 2


def test_refusals_and_truncation_raise_before_parsing():
    refusal = reply(
        "I can't help with that.",
        stop_reason="refusal",
        stop_details=SimpleNamespace(category="cyber", explanation="declined"),
    )
    with pytest.raises(LLMRefusalError) as caught:
        LLMClient(FakeAnthropic(refusal), model="claude-opus-5").structured(Contact, "x")
    assert caught.value.category == "cyber"

    truncated = reply('{"name": "An', stop_reason="max_tokens")
    with pytest.raises(LLMTruncatedError) as cut:
        LLMClient(FakeAnthropic(truncated), model="claude-opus-5").structured(Contact, "x")
    assert cut.value.partial_text == '{"name": "An'


@pytest.mark.parametrize(
    "error,expected",
    [
        (status_error(anthropic.RateLimitError, 429), LLMUnavailableError),
        (status_error(anthropic.InternalServerError, 500), LLMUnavailableError),
        (status_error(anthropic.OverloadedError, 529), LLMUnavailableError),
        (anthropic.APITimeoutError(request=_REQUEST), LLMUnavailableError),
        (anthropic.APIConnectionError(request=_REQUEST), LLMUnavailableError),
        (status_error(anthropic.BadRequestError, 400), LLMRequestError),
        (status_error(anthropic.NotFoundError, 404), LLMRequestError),
        # An unfunded account 400s: callers must see it as "AI is off", not a bad request.
        (
            anthropic.BadRequestError(
                "Your credit balance is too low to access the Anthropic API",
                response=httpx2.Response(400, request=_REQUEST),
                body=None,
            ),
            LLMNotConfiguredError,
        ),
        (status_error(anthropic.AuthenticationError, 401), LLMNotConfiguredError),
        (
            anthropic.APIResponseValidationError(httpx2.Response(200, request=_REQUEST), None),
            LLMError,
        ),
    ],
)
def test_sdk_errors_map_to_llm_errors(error, expected):
    with pytest.raises(expected):
        LLMClient(FakeAnthropic(error), model="claude-opus-5").complete("hi")


def test_validation_errors_do_not_carry_the_model_output():
    secret = "Ana Lopez, 555-0100, ana@example.com"
    fake = FakeAnthropic(*[reply(f'{{"name": "{secret}"}}') for _ in range(2)])
    with pytest.raises(LLMValidationError) as caught:
        LLMClient(fake, model="claude-opus-5").structured(Contact, "x")
    assert caught.value.__cause__ is None
    assert secret not in str(caught.value)


def test_get_llm_requires_an_api_key(configure, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    configure()
    get_llm.cache_clear()
    with pytest.raises(LLMNotConfiguredError):
        get_llm()


def test_get_llm_applies_timeout_retries_and_model_from_settings(configure):
    configure(
        anthropic_api_key="sk-test",
        llm_timeout_seconds="12.5",
        llm_max_retries="4",
        llm_model="claude-sonnet-5",
    )
    get_llm.cache_clear()
    try:
        llm = get_llm()
        assert llm.model == "claude-sonnet-5"
        assert llm._client.timeout == 12.5
        assert llm._client.max_retries == 4
    finally:
        get_llm.cache_clear()
