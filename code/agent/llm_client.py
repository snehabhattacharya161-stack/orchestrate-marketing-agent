"""Provider-agnostic LLM client interface and Google Gemini REST implementation."""

from __future__ import annotations

import json
import os
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

import httpx

from .exceptions import (
    AuthenticationError,
    ConfigurationError,
    LLMTimeoutError,
    LLMTransportError,
    MalformedResponseError,
    QuotaExhaustedError,
    RateLimitError,
)
from .schemas import LLMMessage, LLMResponse, TokenUsage, ToolCall, ToolDefinition


_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
_PLACEHOLDER_KEYS = {"", "your_gemini_api_key_here", "changeme", "replace_me"}


@dataclass(frozen=True)
class LLMConfig:
    """Configuration for the LLM provider loaded from environment variables."""

    provider: str = "google-gemini"
    model: str = "gemini-3.5-flash-lite"
    api_key: str = field(default="", repr=False)
    base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    timeout_seconds: float = 60.0
    max_retries: int = 3
    retry_backoff_seconds: float = 1.0
    temperature: float = 0.0

    @classmethod
    def from_env(cls, dotenv_path: str | os.PathLike[str] | None = None) -> "LLMConfig":
        """Load LLM configuration from environment variables (and optional .env file)."""
        if dotenv_path is not None:
            from dotenv import load_dotenv

            load_dotenv(dotenv_path=dotenv_path, override=False)

        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        model = (
            os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
            or "gemini-3.5-flash-lite"
        )
        base_url = (
            os.environ.get(
                "GEMINI_BASE_URL",
                "https://generativelanguage.googleapis.com/v1beta",
            ).strip()
            or "https://generativelanguage.googleapis.com/v1beta"
        )
        timeout = float(os.environ.get("LLM_TIMEOUT_SECONDS", "60.0"))
        max_retries = int(os.environ.get("LLM_MAX_RETRIES", "3"))
        return cls(
            model=model,
            api_key=api_key,
            base_url=base_url.rstrip("/"),
            timeout_seconds=timeout,
            max_retries=max_retries,
        )


class BaseLLMClient(ABC):
    """Abstract provider interface so orchestration remains provider-independent."""

    provider_name: str
    model_name: str

    @abstractmethod
    def generate(
        self,
        messages: Sequence[LLMMessage],
        tools: Sequence[ToolDefinition] = (),
        expect_json: bool = False,
    ) -> LLMResponse:
        """Send messages and tool declarations to the model and return normalized LLMResponse."""


def _sanitize_schema_for_gemini(schema: Any) -> Any:
    """Recursively strip JSON Schema keys unsupported by Gemini functionDeclarations."""
    if isinstance(schema, list):
        return [_sanitize_schema_for_gemini(item) for item in schema]
    if not isinstance(schema, dict):
        return schema

    disallowed = {"additionalProperties", "$schema", "title", "default"}
    cleaned: dict[str, Any] = {}
    for key, value in schema.items():
        if key in disallowed:
            continue
        if key == "anyOf" and isinstance(value, list):
            non_null = [v for v in value if v != {"type": "null"}]
            if len(non_null) == 1 and isinstance(non_null[0], dict):
                cleaned.update(_sanitize_schema_for_gemini(non_null[0]))
                cleaned["nullable"] = True
                continue
        cleaned[key] = _sanitize_schema_for_gemini(value)
    return cleaned


def _messages_to_gemini_payload(
    messages: Sequence[LLMMessage],
    tools: Sequence[ToolDefinition],
    temperature: float,
    expect_json: bool,
) -> dict[str, Any]:
    """Convert provider-agnostic messages and tools into a Gemini generateContent body."""
    system_parts: list[dict[str, str]] = []
    contents: list[dict[str, Any]] = []

    for msg in messages:
        if msg.role == "system":
            if msg.content:
                system_parts.append({"text": msg.content})
        elif msg.role == "user":
            contents.append({"role": "user", "parts": [{"text": msg.content or ""}]})
        elif msg.role == "assistant":
            parts: list[dict[str, Any]] = []
            if msg.content:
                parts.append({"text": msg.content})
            for tc in msg.tool_calls:
                parts.append(
                    {"functionCall": {"name": tc.name, "args": tc.arguments}}
                )
            contents.append({"role": "model", "parts": parts})
        elif msg.role == "tool":
            parts = []
            for tr in msg.tool_results:
                response_obj = (
                    tr.output
                    if tr.ok and isinstance(tr.output, dict)
                    else {"ok": tr.ok, "result": tr.output, "error": tr.error}
                )
                parts.append(
                    {
                        "functionResponse": {
                            "name": tr.name,
                            "response": response_obj,
                        }
                    }
                )
            contents.append({"role": "user", "parts": parts})

    payload: dict[str, Any] = {
        "contents": contents,
        "generationConfig": {"temperature": temperature},
    }
    if expect_json:
        payload["generationConfig"]["responseMimeType"] = "application/json"
    if system_parts:
        payload["systemInstruction"] = {"parts": system_parts}
    if tools:
        payload["tools"] = [
            {
                "functionDeclarations": [
                    {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": _sanitize_schema_for_gemini(
                            tool.parameters_json_schema
                        ),
                    }
                    for tool in tools
                ]
            }
        ]
    return payload


def _extract_error_message(response: httpx.Response) -> str:
    """Safely extract provider error message without echoing credentials."""
    try:
        data = response.json()
        if isinstance(data, dict) and isinstance(data.get("error"), dict):
            return str(data["error"].get("message", response.text[:300]))
    except ValueError:
        pass
    return response.text[:300]


def _is_quota_exhausted(response: httpx.Response, message: str) -> bool:
    """Distinguish non-retryable quota/billing exhaustion from transient rate limits."""
    lower = message.lower()
    if "exceeded your current quota" in lower or "billing" in lower:
        return True
    if "quota" in lower and ("limit: 0" in lower or "plan and billing" in lower):
        return True
    try:
        data = response.json()
        details = data.get("error", {}).get("details", [])
        for detail in details:
            if isinstance(detail, dict):
                violations = detail.get("violations", [])
                for v in violations:
                    if isinstance(v, dict) and "quota" in str(v.get("quotaId", "")).lower():
                        if "perday" in str(v.get("quotaId", "")).lower() or "free_tier" in str(v.get("quotaId", "")).lower():
                            return True
    except ValueError:
        pass
    return False


class GeminiClient(BaseLLMClient):
    """Google Gemini REST API client with retries, timeouts, and token accounting."""

    def __init__(
        self,
        config: LLMConfig | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        """Initialize GeminiClient; rejects missing or placeholder API keys."""
        self.config = config or LLMConfig.from_env()
        if self.config.api_key in _PLACEHOLDER_KEYS:
            raise ConfigurationError(
                "Missing GEMINI_API_KEY environment variable. Set GEMINI_API_KEY in your environment or .env file."
            )
        self.provider_name = self.config.provider
        self.model_name = self.config.model
        self._transport = transport
        self._sleep = sleep_fn

    def _post_with_retries(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Send generateContent request with bounded retries on transient failures."""
        url = f"{self.config.base_url}/models/{self.config.model}:generateContent"
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.config.api_key,
        }

        last_exc: Exception | None = None
        attempts = self.config.max_retries + 1

        with httpx.Client(
            timeout=self.config.timeout_seconds,
            transport=self._transport,
        ) as client:
            for attempt in range(attempts):
                try:
                    response = client.post(url, headers=headers, json=payload)
                except httpx.TimeoutException as exc:
                    last_exc = exc
                    if attempt + 1 < attempts:
                        self._sleep(self.config.retry_backoff_seconds * (2**attempt))
                        continue
                    raise LLMTimeoutError(
                        f"Gemini request timed out after {attempts} attempts."
                    ) from exc
                except httpx.HTTPError as exc:
                    last_exc = exc
                    if attempt + 1 < attempts:
                        self._sleep(self.config.retry_backoff_seconds * (2**attempt))
                        continue
                    raise LLMTransportError(f"Gemini transport error: {exc}") from exc

                if response.status_code in (401, 403):
                    msg = _extract_error_message(response)
                    raise AuthenticationError(
                        f"Gemini authentication failed ({response.status_code}): {msg}"
                    )

                if response.status_code == 429:
                    msg = _extract_error_message(response)
                    if _is_quota_exhausted(response, msg):
                        raise QuotaExhaustedError(f"Gemini quota exhausted: {msg}")
                    if attempt + 1 < attempts:
                        self._sleep(self.config.retry_backoff_seconds * (2**attempt))
                        continue
                    raise RateLimitError(f"Gemini rate limit exceeded: {msg}")

                if response.status_code in _RETRYABLE_STATUS_CODES:
                    msg = _extract_error_message(response)
                    if attempt + 1 < attempts:
                        self._sleep(self.config.retry_backoff_seconds * (2**attempt))
                        continue
                    raise LLMTransportError(
                        f"Gemini server error ({response.status_code}): {msg}"
                    )

                if response.status_code >= 400:
                    msg = _extract_error_message(response)
                    raise LLMTransportError(
                        f"Gemini API error ({response.status_code}): {msg}"
                    )

                try:
                    parsed = response.json()
                except (ValueError, json.JSONDecodeError) as exc:
                    raise MalformedResponseError(
                        "Gemini returned non-JSON response body."
                    ) from exc

                if not isinstance(parsed, dict):
                    raise MalformedResponseError(
                        "Gemini response root must be a JSON object."
                    )
                return parsed

        raise LLMTransportError(f"Gemini request failed: {last_exc}")

    def _parse_response(self, raw: dict[str, Any]) -> LLMResponse:
        """Parse Gemini JSON response into normalized LLMResponse and TokenUsage."""
        candidates = raw.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            raise MalformedResponseError(
                "Gemini response missing non-empty 'candidates' list."
            )
        first = candidates[0]
        if not isinstance(first, dict):
            raise MalformedResponseError("Gemini candidate entry must be an object.")

        content = first.get("content")
        if not isinstance(content, dict) or not isinstance(content.get("parts"), list):
            raise MalformedResponseError(
                "Gemini candidate missing 'content.parts' list."
            )

        text_chunks: list[str] = []
        tool_calls: list[ToolCall] = []

        for idx, part in enumerate(content["parts"]):
            if not isinstance(part, dict):
                raise MalformedResponseError("Gemini content part must be an object.")
            if "text" in part and part["text"] is not None:
                text_chunks.append(str(part["text"]))
            elif "functionCall" in part:
                fc = part["functionCall"]
                if not isinstance(fc, dict) or not isinstance(fc.get("name"), str):
                    raise MalformedResponseError(
                        "Malformed 'functionCall' part in Gemini response."
                    )
                args = fc.get("args", {})
                if args is None:
                    args = {}
                if not isinstance(args, dict):
                    raise MalformedResponseError(
                        "Gemini 'functionCall.args' must be a JSON object."
                    )
                tool_calls.append(
                    ToolCall(
                        call_id=f"call_{idx + 1}",
                        name=fc["name"],
                        arguments=args,
                    )
                )

        if not text_chunks and not tool_calls:
            raise MalformedResponseError(
                "Gemini candidate contained neither text nor functionCall parts."
            )

        meta = raw.get("usageMetadata") or {}
        if not isinstance(meta, dict):
            meta = {}
        input_tokens = int(meta.get("promptTokenCount") or 0)
        output_tokens = int(meta.get("candidatesTokenCount") or 0)
        total_tokens = int(meta.get("totalTokenCount") or (input_tokens + output_tokens))

        usage = TokenUsage(
            provider=self.provider_name,
            model=self.model_name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            model_calls=1,
        )
        return LLMResponse(
            text="\n".join(text_chunks) if text_chunks else None,
            tool_calls=tool_calls,
            usage=usage,
            finish_reason=first.get("finishReason"),
            raw_response_id=raw.get("responseId"),
        )

    def generate_raw(self, payload: dict[str, Any]) -> LLMResponse:
        """Execute a pre-built Gemini generateContent payload with retries and token tracking."""
        raw = self._post_with_retries(payload)
        return self._parse_response(raw)

    def generate(
        self,
        messages: Sequence[LLMMessage],
        tools: Sequence[ToolDefinition] = (),
        expect_json: bool = False,
    ) -> LLMResponse:
        """Execute one Gemini generateContent turn and return normalized LLMResponse."""
        payload = _messages_to_gemini_payload(
            messages=messages,
            tools=tools,
            temperature=self.config.temperature,
            expect_json=expect_json,
        )
        return self.generate_raw(payload)
