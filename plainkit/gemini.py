"""Gemini calls with retry, backoff, a timeout, a token cap and a clear quota error.

Free tier only: nothing here needs a billing account. Model names on the free tier
change, so the default comes from ``GEMINI_MODEL`` and can be overridden per call;
check the model list for your key rather than trusting a hard-coded name.

    from plainkit.gemini import generate
    print(generate(api_key, "Summarise this email in one line: ..."))
"""
from __future__ import annotations

import json
import os
import random
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional

from ._http import HttpRequest, HttpResponse, NetworkError, Transport, urllib_transport

ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")

RETRYABLE_STATUS = frozenset({408, 429, 500, 502, 503, 504})


class GeminiError(Exception):
    """Any failure that is not a retryable quota wall."""


class GeminiQuotaError(GeminiError):
    """The free tier quota for this model is used up. Waiting a few seconds will not help."""

    def __init__(self, message: str, *, retry_after: Optional[float] = None, model: Optional[str] = None) -> None:
        self.retry_after = retry_after
        self.model = model
        super().__init__(message)


class GeminiAuthError(GeminiError):
    """The API key was rejected."""


@dataclass(frozen=True)
class GeminiReply:
    text: str
    model: str
    finish_reason: Optional[str] = None
    usage: Mapping[str, int] = field(default_factory=dict)


class GeminiClient:
    """Reusable client. Keep one per process so the timeout and retry settings stay in one place."""

    def __init__(
        self,
        api_key: str,
        *,
        model: Optional[str] = None,
        transport: Transport = urllib_transport,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        random_value: Callable[[], float] = random.random,
        max_attempts: int = 3,
        timeout: float = 45.0,
        max_output_tokens: int = 1024,
        base_delay: float = 1.5,
    ) -> None:
        if not api_key:
            raise ValueError("GeminiClient needs an API key")
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self.api_key = api_key
        self.model = model or DEFAULT_MODEL
        self.max_attempts = max_attempts
        self.timeout = timeout
        self.max_output_tokens = max_output_tokens
        self.base_delay = base_delay
        self._transport = transport
        self._sleep = sleep
        self._clock = clock
        self._random = random_value

    def generate(
        self,
        prompt: str,
        *,
        system: Optional[str] = None,
        temperature: Optional[float] = None,
        max_output_tokens: Optional[int] = None,
        model: Optional[str] = None,
        max_attempts: Optional[int] = None,
    ) -> GeminiReply:
        """Send one prompt and return the reply text.

        Retries 429/5xx and network failures with exponential backoff. Raises
        GeminiQuotaError when the free quota is spent, GeminiAuthError on a bad key.
        """
        if not prompt or not prompt.strip():
            raise ValueError("prompt is empty")
        model_name = model or self.model
        attempts = max_attempts or self.max_attempts
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": max_output_tokens or self.max_output_tokens},
        }
        if temperature is not None:
            payload["generationConfig"]["temperature"] = temperature
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        body = json.dumps(payload).encode("utf-8")
        url = ENDPOINT.format(model=model_name)
        last_error: Optional[Exception] = None
        for attempt in range(1, attempts + 1):
            started = self._clock()
            try:
                response = self._transport(
                    HttpRequest(
                        method="POST",
                        url=url,
                        headers={"Content-Type": "application/json", "x-goog-api-key": self.api_key},
                        body=body,
                        timeout=self.timeout,
                    )
                )
            except NetworkError as error:
                last_error = GeminiError(f"Gemini request failed before a reply: {error}")
                self._wait(attempt, attempts, model_name)
                continue
            if response.status == 200:
                return _reply(response, model_name, self._clock() - started)
            error = _error_from(response, model_name)
            if isinstance(error, GeminiQuotaError):
                raise error
            if response.status not in RETRYABLE_STATUS and response.status < 500:
                raise error
            last_error = error
            self._wait(attempt, attempts, model_name, response=response)
        raise GeminiError(
            f"Gemini gave up after {attempts} attempts on {model_name}: {last_error}"
        )

    def _wait(
        self,
        attempt: int,
        attempts: int,
        model: str,
        *,
        response: Optional[HttpResponse] = None,
    ) -> None:
        if attempt >= attempts:
            return
        delay = self.base_delay * (2 ** (attempt - 1))
        delay += delay * 0.25 * self._random()
        retry_after = _retry_after(response) if response is not None else None
        if retry_after is not None:
            delay = max(delay, min(retry_after, 30.0))
        self._sleep(delay)


def generate(
    api_key: str,
    prompt: str,
    *,
    system: Optional[str] = None,
    model: Optional[str] = None,
    max_output_tokens: int = 1024,
    temperature: Optional[float] = None,
    max_attempts: int = 3,
    timeout: float = 45.0,
    transport: Transport = urllib_transport,
    sleep: Callable[[float], None] = time.sleep,
    random_value: Callable[[], float] = random.random,
) -> str:
    """One call, one string. The short form of GeminiClient for scripts and n8n-style jobs."""
    client = GeminiClient(
        api_key,
        model=model,
        transport=transport,
        sleep=sleep,
        random_value=random_value,
        max_attempts=max_attempts,
        timeout=timeout,
        max_output_tokens=max_output_tokens,
    )
    return client.generate(prompt, system=system, temperature=temperature).text


def _reply(response: HttpResponse, model: str, elapsed: float) -> GeminiReply:
    payload = response.json() or {}
    candidates = payload.get("candidates") or []
    if not candidates:
        blocked = (payload.get("promptFeedback") or {}).get("blockReason")
        raise GeminiError(
            f"Gemini returned no candidates for {model}"
            + (f"; the prompt was blocked ({blocked})" if blocked else "")
        )
    candidate = candidates[0]
    parts = (candidate.get("content") or {}).get("parts") or []
    text = "".join(part.get("text", "") for part in parts).strip()
    usage = payload.get("usageMetadata") or {}
    return GeminiReply(
        text=text,
        model=model,
        finish_reason=candidate.get("finishReason"),
        usage={key: value for key, value in usage.items() if isinstance(value, int)},
    )


def _error_from(response: HttpResponse, model: str) -> GeminiError:
    try:
        payload = response.json() or {}
    except ValueError:
        payload = {}
    error = payload.get("error") if isinstance(payload, dict) else {}
    error = error if isinstance(error, dict) else {}
    message = str(error.get("message") or f"Gemini returned HTTP {response.status}")
    status = str(error.get("status") or "")
    lowered = f"{status} {message}".lower()
    if response.status == 429 and ("quota" in lowered or "resource_exhausted" in lowered):
        return GeminiQuotaError(
            f"Gemini free-tier quota is used up for {model}: {message}. "
            "Wait for the daily reset, use a smaller max_output_tokens, or switch to another "
            "free-tier model with GEMINI_MODEL; retrying now will not succeed.",
            retry_after=_retry_after(response),
            model=model,
        )
    if response.status in (401, 403) or "api key" in lowered:
        return GeminiAuthError(f"Gemini rejected the API key: {message}")
    return GeminiError(f"Gemini error on {model} (HTTP {response.status}): {message}")


def _retry_after(response: Optional[HttpResponse]) -> Optional[float]:
    if response is None:
        return None
    header = response.header("retry-after")
    if header:
        try:
            return float(header)
        except ValueError:
            pass
    try:
        payload = response.json() or {}
    except ValueError:
        return None
    for detail in (payload.get("error") or {}).get("details") or []:
        delay = detail.get("retryDelay") if isinstance(detail, dict) else None
        if isinstance(delay, str) and delay.endswith("s"):
            try:
                return float(delay[:-1])
            except ValueError:
                continue
    return None
