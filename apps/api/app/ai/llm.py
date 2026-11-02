"""The single entry point for LLM calls. Every Claude request in StaffPilot goes through here.

- Timeouts and retries: the Anthropic SDK retries connection errors, 408/409/429 and 5xx
  with exponential backoff. We set the attempt count and per-attempt timeout from settings.
- Token logging: every call logs the prompt id, model, token usage, latency and request id.
- Structured output: structured() constrains the response to a Pydantic schema (JSON
  schema output format), checks the stop reason, then validates. One retry on a bad output.
- Refusals: Claude Opus 5 / Fable 5 can decline a request. With server-side fallbacks on
  (the default) the API re-runs it on a fallback model; a refusal that survives raises
  LLMRefusalError.
"""

import logging
import time
import uuid
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Literal

import anthropic
from pydantic import BaseModel, ValidationError

from app.ai.audit import current_scope, digest, record, text_digest
from app.ai.errors import MissingAgencyError
from app.ai.prompts import Prompt
from app.core.config import get_settings
from app.core.errors import TooManyRequestsError

logger = logging.getLogger(__name__)

Effort = Literal["low", "medium", "high", "xhigh", "max"]
Messages = str | list[dict[str, Any]]

DEFAULT_MAX_TOKENS = 16_000
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Models whose safety classifiers can refuse and that support `fallbacks: "default"`.
_FALLBACK_MODEL_PREFIXES = ("claude-opus-5", "claude-fable-5")


class LLMError(Exception):
    pass


class LLMNotConfiguredError(LLMError):
    """No usable credentials. Set ANTHROPIC_API_KEY."""


class LLMUnavailableError(LLMError):
    """Rate limited, overloaded, timed out or unreachable, even after retries. Try later."""


class LLMRequestError(LLMError):
    """The API rejected the request itself (4xx). Retrying the same request won't help."""


class LLMRefusalError(LLMError):
    def __init__(self, category: str | None, explanation: str | None) -> None:
        super().__init__(f"model declined the request (category={category})")
        self.category = category
        self.explanation = explanation


class LLMTruncatedError(LLMError):
    """The response hit max_tokens before it finished."""

    def __init__(self, message: str, partial_text: str) -> None:
        super().__init__(message)
        self.partial_text = partial_text


class LLMValidationError(LLMError):
    """The output didn't match the requested schema, even after a retry."""


@dataclass(frozen=True, slots=True)
class LLMUsage:
    input_tokens: int
    output_tokens: int
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0


@dataclass(frozen=True, slots=True)
class LLMText:
    text: str
    model: str
    usage: LLMUsage
    latency_ms: int
    request_id: str | None


@dataclass(frozen=True, slots=True)
class LLMResult[T: BaseModel]:
    output: T
    model: str
    usage: LLMUsage
    latency_ms: int
    request_id: str | None


class LLMClient:
    def __init__(self, client: Any, *, model: str, refusal_fallback: bool = True) -> None:
        self._client = client
        self.model = model
        self._refusal_fallback = refusal_fallback

    def complete(
        self,
        messages: Messages,
        *,
        system: str | Prompt | None = None,
        name: str | None = None,
        model: str | None = None,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        effort: Effort | None = None,
    ) -> LLMText:
        """Plain-text completion."""
        model = model or self.model
        name = name or _default_name(system)
        params = _params(messages, system, model, max_tokens, effort, output_format=None)
        response, latency_ms = self._send(params, name=name)
        text = _text_of(response)
        _check_stop(response, name, text)
        return LLMText(text, response.model, _usage(response), latency_ms, _request_id(response))

    def structured[T: BaseModel](
        self,
        schema: type[T],
        messages: Messages,
        *,
        system: str | Prompt | None = None,
        name: str | None = None,
        model: str | None = None,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        effort: Effort | None = None,
        validation_retries: int = 1,
    ) -> LLMResult[T]:
        """Completion constrained to `schema`, returned as a validated instance of it."""
        model = model or self.model
        name = name or _default_name(system)
        output_format = {
            "type": "json_schema",
            "schema": anthropic.transform_schema(schema.model_json_schema()),
        }
        params = _params(messages, system, model, max_tokens, effort, output_format)
        attempts = validation_retries + 1
        last_error: ValidationError | None = None
        for attempt in range(1, attempts + 1):
            response, latency_ms = self._send(params, name=name)
            text = _text_of(response)
            _check_stop(response, name, text)
            try:
                output = schema.model_validate_json(text)
            except ValidationError as exc:
                last_error = exc
                logger.warning(
                    "llm output failed validation name=%s schema=%s attempt=%d/%d errors=%d",
                    name,
                    schema.__name__,
                    attempt,
                    attempts,
                    exc.error_count(),
                )
                continue
            return LLMResult(
                output, response.model, _usage(response), latency_ms, _request_id(response)
            )
        # `from None`: pydantic errors quote the model's output, which may hold resume PII.
        raise LLMValidationError(
            f"{name}: output did not match {schema.__name__} after {attempts} attempts"
            f" ({last_error.error_count() if last_error else 0} errors)"
        ) from None

    def _send(self, params: dict[str, Any], *, name: str) -> tuple[Any, int]:
        """One audited call. Refuses (MissingAgencyError, not an LLMError, so no fallback hides it)
        when no agency is in scope."""
        scope = current_scope()
        inputs = digest({"system": str(params.get("system")), "messages": params["messages"]})
        from app.modules.billing.usage import ai_call_allowed, record_ai_call

        if scope == "system":
            # The system scope has no agency, so its calls would skip the usage limit.
            raise MissingAgencyError(
                "Model calls need an agency scope; the system scope is unmetered."
            )
        agency_id = scope if isinstance(scope, uuid.UUID) else None
        if not ai_call_allowed(agency_id):
            raise TooManyRequestsError("Your agency has reached its monthly AI usage limit.")
        try:
            response, latency_ms = self._call(params, name=name)
        except LLMError as exc:
            record(
                scope=scope, prompt=name, model=params["model"], status=type(exc).__name__,
                input_hash=inputs, output_hash=None, request_id=None,
                input_tokens=0, output_tokens=0, latency_ms=0,
            )  # fmt: skip
            raise
        record_ai_call(agency_id)
        usage = _usage(response)
        record(
            scope=scope, prompt=name, model=response.model, status="ok",
            input_hash=inputs, output_hash=text_digest(_text_of(response)),
            request_id=_request_id(response), input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens, latency_ms=latency_ms,
        )  # fmt: skip
        return response, latency_ms

    def _call(self, params: dict[str, Any], *, name: str) -> tuple[Any, int]:
        model = params["model"]
        messages_api = self._client.messages
        if self._refusal_fallback and model.startswith(_FALLBACK_MODEL_PREFIXES):
            messages_api = self._client.beta.messages
            params = {**params, "betas": [FALLBACK_BETA], "fallbacks": "default"}

        started = time.perf_counter()
        try:
            response = messages_api.create(**params)
        except anthropic.RateLimitError as exc:
            raise LLMUnavailableError(f"{name}: rate limited after retries") from exc
        except (
            anthropic.InternalServerError,
            anthropic.OverloadedError,
            anthropic.ServiceUnavailableError,
            anthropic.DeadlineExceededError,
        ) as exc:
            raise LLMUnavailableError(f"{name}: Anthropic API error {exc.status_code}") from exc
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
            raise LLMNotConfiguredError(f"{name}: API key rejected ({exc.status_code})") from exc
        except anthropic.APIStatusError as exc:
            if exc.status_code >= 500:
                raise LLMUnavailableError(f"{name}: Anthropic API error {exc.status_code}") from exc
            # An unfunded account is a 400, not a 401. It means the same thing to us as a
            # missing key: AI is off until someone tops up, so callers take the same path.
            if "credit balance" in str(getattr(exc, "message", "") or exc).lower():
                raise LLMNotConfiguredError(
                    "The Anthropic account is out of credits. Add credits to use AI features."
                ) from exc
            raise LLMRequestError(f"{name}: request rejected ({exc.status_code})") from exc
        except anthropic.APIConnectionError as exc:  # includes APITimeoutError
            raise LLMUnavailableError(f"{name}: could not reach the Anthropic API") from exc
        except anthropic.CredentialsError as exc:
            raise LLMNotConfiguredError("Set ANTHROPIC_API_KEY to use AI features") from exc
        except anthropic.AnthropicError as exc:  # e.g. APIResponseValidationError
            raise LLMError(f"{name}: {type(exc).__name__}") from exc
        latency_ms = round((time.perf_counter() - started) * 1000)

        usage = _usage(response)
        logger.info(
            "llm call name=%s model=%s served_by=%s stop=%s input_tokens=%d output_tokens=%d "
            "cache_read=%d cache_write=%d latency_ms=%d request_id=%s",
            name,
            model,
            response.model,
            response.stop_reason,
            usage.input_tokens,
            usage.output_tokens,
            usage.cache_read_input_tokens,
            usage.cache_creation_input_tokens,
            latency_ms,
            _request_id(response),
        )
        return response, latency_ms


def _default_name(system: str | Prompt | None) -> str:
    return system.id if isinstance(system, Prompt) else "adhoc"


def _params(
    messages: Messages,
    system: str | Prompt | None,
    model: str,
    max_tokens: int,
    effort: Effort | None,
    output_format: dict[str, Any] | None,
) -> dict[str, Any]:
    if isinstance(messages, str):
        messages = [{"role": "user", "content": messages}]
    params: dict[str, Any] = {"model": model, "max_tokens": max_tokens, "messages": messages}
    if system is not None:
        params["system"] = system.text if isinstance(system, Prompt) else system
    output_config: dict[str, Any] = {}
    if effort is not None:
        output_config["effort"] = effort
    if output_format is not None:
        output_config["format"] = output_format
    if output_config:
        params["output_config"] = output_config
    return params


def _text_of(response: Any) -> str:
    return "".join(block.text for block in response.content if block.type == "text")


def _check_stop(response: Any, name: str, text: str) -> None:
    if response.stop_reason == "refusal":
        details = response.stop_details
        raise LLMRefusalError(
            getattr(details, "category", None), getattr(details, "explanation", None)
        )
    if response.stop_reason == "max_tokens":
        raise LLMTruncatedError(f"{name}: response hit max_tokens", partial_text=text)


def _usage(response: Any) -> LLMUsage:
    usage = response.usage
    return LLMUsage(
        input_tokens=usage.input_tokens or 0,
        output_tokens=usage.output_tokens or 0,
        cache_read_input_tokens=usage.cache_read_input_tokens or 0,
        cache_creation_input_tokens=usage.cache_creation_input_tokens or 0,
    )


def _request_id(response: Any) -> str | None:
    return getattr(response, "_request_id", None)


@lru_cache
def get_llm() -> LLMClient:
    settings = get_settings()
    # The server only uses an explicit key: without one the SDK fails later with a TypeError.
    if settings.anthropic_api_key is None:
        raise LLMNotConfiguredError("Set ANTHROPIC_API_KEY to use AI features")
    client = anthropic.Anthropic(
        api_key=settings.anthropic_api_key.get_secret_value(),
        timeout=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
    )
    return LLMClient(
        client, model=settings.llm_model, refusal_fallback=settings.llm_refusal_fallback
    )
