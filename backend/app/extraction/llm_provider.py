"""Provider-independent LLM interface.

Providers
---------
* ``OpenAIProvider`` - OpenAI Chat Completions with strict JSON-schema
  structured outputs. With ``LLM_PROVIDER=openai_compatible`` the same client
  talks to any OpenAI-compatible endpoint (Azure OpenAI, OpenRouter, Groq,
  Together, vLLM, Ollama...) via ``OPENAI_BASE_URL``.
* ``MockProvider`` - deterministic canned responses for unit tests. It is
  never selected implicitly and always reports itself as ``mock``.

Every response is parsed and validated with Pydantic; invalid JSON or schema
violations raise ``LLMResponseError`` and are never accepted silently.
"""
from __future__ import annotations

import json
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import httpx
from pydantic import ValidationError
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.core.config import get_settings
from app.extraction.prompts import SYSTEM_PROMPT
from app.extraction.schemas import RawExtraction

log = logging.getLogger(__name__)


class LLMError(RuntimeError):
    """Base class for provider failures."""


class LLMTransientError(LLMError):
    """Retryable: timeouts, 429, 5xx."""


class LLMResponseError(LLMError):
    """The provider answered but the output was not valid against the schema."""


class LLMConfigError(LLMError):
    """Provider misconfigured (e.g. missing API key)."""


@dataclass
class LLMResult:
    data: RawExtraction
    raw_text: str
    model: str
    provider: str
    usage: dict[str, Any] = field(default_factory=dict)
    latency_ms: int = 0


# --------------------------------------------------------------------------- JSON schema
def _nullable(t: str) -> dict[str, Any]:
    return {"type": [t, "null"]}


def _field_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["value", "evidence", "page", "confidence"],
        "properties": {
            "value": _nullable("string"),
            "evidence": _nullable("string"),
            "page": _nullable("integer"),
            "confidence": _nullable("number"),
        },
    }


def extraction_json_schema() -> dict[str, Any]:
    scalar = ["invoice_number", "invoice_date", "supplier_name", "customer_name", "currency", "subtotal", "tax",
              "tax_rate", "discount", "shipping", "other_charges", "total"]
    line_item = {
        "type": "object",
        "additionalProperties": False,
        "required": ["description", "quantity", "unit_price", "amount", "tax", "page", "evidence"],
        "properties": {
            "description": _nullable("string"),
            "quantity": _nullable("string"),
            "unit_price": _nullable("string"),
            "amount": _nullable("string"),
            "tax": _nullable("string"),
            "page": _nullable("integer"),
            "evidence": _nullable("string"),
        },
    }
    props: dict[str, Any] = {
        "document_type": {"type": "string", "enum": ["invoice", "receipt", "credit_note", "statement", "other"]}
    }
    props.update({name: _field_schema() for name in scalar})
    props["line_items"] = {"type": "array", "items": line_item}
    props["warnings"] = {"type": "array", "items": {"type": "string"}}
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(props.keys()),
        "properties": props,
    }


def parse_llm_json(text: str) -> RawExtraction:
    """Parse and validate model output. Tolerates a ```json fence, nothing else."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        cleaned = cleaned[4:] if cleaned.lower().startswith("json") else cleaned
    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise LLMResponseError(f"Model returned invalid JSON: {exc.msg} at pos {exc.pos}") from exc
    try:
        return RawExtraction.model_validate(payload)
    except ValidationError as exc:
        raise LLMResponseError(f"Model output failed schema validation: {exc.error_count()} error(s)") from exc


# --------------------------------------------------------------------------- providers
class LLMProvider(ABC):
    name: str
    model: str

    @abstractmethod
    def extract(self, user_prompt: str) -> LLMResult: ...


class OpenAIProvider(LLMProvider):
    def __init__(self, *, compatible: bool = False, client: httpx.Client | None = None):
        s = get_settings()
        if not s.openai_api_key:
            raise LLMConfigError("OPENAI_API_KEY is not set")
        self.name = "openai_compatible" if compatible else "openai"
        self.model = s.openai_model
        self.base_url = s.openai_base_url.rstrip("/")
        self.settings = s
        self._client = client or httpx.Client(timeout=s.llm_timeout_seconds)
        self._headers = {"Authorization": f"Bearer {s.openai_api_key}", "Content-Type": "application/json"}

    def _payload(self, user_prompt: str) -> dict[str, Any]:
        return {
            "model": self.model,
            "temperature": self.settings.llm_temperature,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user_prompt}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "invoice_extraction", "strict": True, "schema": extraction_json_schema()},
            },
        }

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            resp = self._client.post(f"{self.base_url}/chat/completions", json=payload, headers=self._headers)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise LLMTransientError(f"{type(exc).__name__}") from exc
        if resp.status_code == 429 or resp.status_code >= 500:
            raise LLMTransientError(f"HTTP {resp.status_code}")
        if resp.status_code in (401, 403):
            raise LLMConfigError(f"Authentication failed (HTTP {resp.status_code})")
        if resp.status_code >= 400:
            # never log the request body (it contains document text)
            raise LLMError(f"HTTP {resp.status_code}: {resp.text[:300]}")
        return resp.json()

    def extract(self, user_prompt: str) -> LLMResult:
        s = self.settings

        @retry(
            retry=retry_if_exception_type(LLMTransientError),
            stop=stop_after_attempt(max(1, s.llm_max_retries)),
            wait=wait_exponential(multiplier=1, min=1, max=20),
            reraise=True,
        )
        def _call() -> dict[str, Any]:
            return self._post(self._payload(user_prompt))

        start = time.perf_counter()
        body = _call()
        latency = int((time.perf_counter() - start) * 1000)
        try:
            choice = body["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMResponseError("Unexpected response shape") from exc
        if message.get("refusal"):
            raise LLMResponseError(f"Model refused: {message['refusal'][:200]}")
        if choice.get("finish_reason") == "length":
            raise LLMResponseError("Model output was truncated (finish_reason=length)")
        text = message.get("content") or ""
        data = parse_llm_json(text)
        usage = body.get("usage") or {}
        prompt_tokens = int(usage.get("prompt_tokens", 0))
        completion_tokens = int(usage.get("completion_tokens", 0))
        cost = prompt_tokens / 1000 * s.llm_input_cost_per_1k + completion_tokens / 1000 * s.llm_output_cost_per_1k
        return LLMResult(
            data=data,
            raw_text=text,
            model=body.get("model", self.model),
            provider=self.name,
            usage={
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
                "estimated_cost_usd": round(cost, 6),
                "latency_ms": latency,
            },
            latency_ms=latency,
        )


class MockProvider(LLMProvider):
    """Deterministic provider for tests. Returns queued JSON strings in order."""

    name = "mock"

    def __init__(self, responses: list[str] | None = None, model: str = "mock-model"):
        self.responses = list(responses or [])
        self.model = model
        self.calls: list[str] = []

    def extract(self, user_prompt: str) -> LLMResult:
        self.calls.append(user_prompt)
        if not self.responses:
            raise LLMError("MockProvider has no queued responses")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        data = parse_llm_json(item)
        return LLMResult(data=data, raw_text=item, model=self.model, provider="mock",
                         usage={"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "estimated_cost_usd": 0.0})


_override: LLMProvider | None = None


def set_provider_override(provider: LLMProvider | None) -> None:
    """Tests inject a MockProvider here."""
    global _override
    _override = provider


def get_llm_provider() -> LLMProvider | None:
    """Return the configured LLM provider, or None when running in heuristic mode."""
    if _override is not None:
        return _override
    s = get_settings()
    if s.llm_provider in ("openai", "openai_compatible"):
        return OpenAIProvider(compatible=s.llm_provider == "openai_compatible")
    if s.llm_provider == "mock":
        raise LLMConfigError("LLM_PROVIDER=mock is only available in tests via set_provider_override()")
    return None
