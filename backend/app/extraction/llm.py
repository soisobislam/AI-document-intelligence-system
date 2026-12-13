"""Thin LLM clients that return parsed JSON. Swappable via LLM_PROVIDER."""

import json
import logging
import time
from typing import Protocol

import httpx

from app.config import Settings
from app.extraction.prompts import RESPONSE_SCHEMA, SYSTEM_PROMPT, to_json_schema

log = logging.getLogger(__name__)
_RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class LLMError(Exception):
    """The LLM could not produce a usable answer (network, quota, bad JSON...)."""


class LLMClient(Protocol):
    name: str

    def extract_json(self, user_prompt: str) -> dict: ...


class _HttpLLM:
    name = "llm"

    def __init__(self, settings: Settings, client: httpx.Client | None = None):
        self.settings = settings
        self.client = client or httpx.Client(timeout=settings.llm_timeout_seconds)

    def _post(self, url: str, payload: dict, headers: dict | None = None) -> dict:
        """POST with exponential backoff on rate limits and transient server errors."""
        delay = 2.0
        for attempt in range(1, self.settings.llm_max_retries + 1):
            try:
                response = self.client.post(url, json=payload, headers=headers)
            except httpx.HTTPError as exc:
                error: str = f"{type(exc).__name__}: {exc}"
            else:
                if response.status_code == 200:
                    return response.json()
                error = f"HTTP {response.status_code}: {response.text[:300]}"
                if response.status_code not in _RETRYABLE_STATUS:
                    raise LLMError(f"{self.name} request failed: {error}")
                retry_after = response.headers.get("retry-after")
                if retry_after and retry_after.isdigit():
                    delay = max(delay, float(retry_after))
            if attempt < self.settings.llm_max_retries:
                log.warning("%s attempt %d failed (%s); retrying in %.0fs", self.name, attempt, error, delay)
                time.sleep(delay)
                delay *= 2
        raise LLMError(f"{self.name} request failed after {self.settings.llm_max_retries} attempts: {error}")

    @staticmethod
    def _parse(text: str) -> dict:
        text = text.strip()
        if text.startswith("```"):  # tolerate fenced output
            text = text.strip("`").removeprefix("json").strip()
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise LLMError(f"LLM returned invalid JSON: {exc}") from exc
        if not isinstance(data, dict):
            raise LLMError("LLM returned JSON that is not an object")
        return data


class GeminiClient(_HttpLLM):
    name = "gemini"
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def extract_json(self, user_prompt: str) -> dict:
        payload = {
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0,
                "responseMimeType": "application/json",
                "responseSchema": RESPONSE_SCHEMA,
            },
        }
        url = f"{self.BASE_URL}/{self.settings.gemini_model}:generateContent"
        body = self._post(url, payload, headers={"x-goog-api-key": self.settings.gemini_api_key})
        try:
            text = body["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError) as exc:
            reason = body.get("promptFeedback") or body.get("candidates", [{}])[0].get("finishReason")
            raise LLMError(f"Gemini returned no content ({reason})") from exc
        return self._parse(text)


class OllamaClient(_HttpLLM):
    name = "ollama"

    def extract_json(self, user_prompt: str) -> dict:
        payload = {
            "model": self.settings.ollama_model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            "format": to_json_schema(RESPONSE_SCHEMA),
            "stream": False,
            "options": {"temperature": 0},
        }
        body = self._post(f"{self.settings.ollama_url.rstrip('/')}/api/chat", payload)
        try:
            return self._parse(body["message"]["content"])
        except (KeyError, TypeError) as exc:
            raise LLMError("Ollama returned an unexpected payload") from exc


def build_llm_client(settings: Settings) -> LLMClient | None:
    """Return the configured client, or None to use the rule-based extractor only."""
    if settings.llm_provider == "gemini":
        if not settings.gemini_api_key:
            log.warning("LLM_PROVIDER=gemini but GEMINI_API_KEY is empty; using rule-based extraction")
            return None
        return GeminiClient(settings)
    if settings.llm_provider == "ollama":
        return OllamaClient(settings)
    return None
