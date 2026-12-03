"""Swappable LLM provider interface supporting Ollama, OpenAI-compatible APIs, and outages."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

import httpx


class LLMUnavailableError(RuntimeError):
    """Raised when an LLM backend is unreachable, disabled, or returns invalid HTTP status."""


class LLMProvider(ABC):
    """Abstract interface for open-source (Ollama) or hosted OpenAI-compatible LLMs."""

    @abstractmethod
    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        json_mode: bool = False,
    ) -> str:
        """Return model text completion given separated system and user prompts."""


class TemplateOnlyProvider(LLMProvider):
    """Deterministic no-LLM provider forcing structured template explanations."""

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        json_mode: bool = False,
    ) -> str:
        raise LLMUnavailableError("LLM provider configured as template_only")


class OllamaProvider(LLMProvider):
    """Local/container Ollama HTTP chat provider."""

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = "llama3.2:3b",
        timeout_seconds: float = 15.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._timeout = timeout_seconds
        self._http_client = http_client

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        json_mode: bool = False,
    ) -> str:
        payload: dict[str, Any] = {
            "model": self._model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "options": {"temperature": 0.1},
        }
        if json_mode:
            payload["format"] = "json"

        own = self._http_client is None
        client = self._http_client or httpx.Client(timeout=self._timeout)
        try:
            resp = client.post(f"{self._base_url}/api/chat", json=payload)
            resp.raise_for_status()
            data = resp.json()
            content = data.get("message", {}).get("content", "")
            if not content:
                raise LLMUnavailableError("Empty response from Ollama")
            return str(content)
        except Exception as exc:
            raise LLMUnavailableError(f"Ollama request failed: {exc}") from exc
        finally:
            if own:
                client.close()


class OpenAICompatibleProvider(LLMProvider):
    """OpenAI-compatible /v1/chat/completions HTTP provider."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float = 15.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_seconds
        self._http_client = http_client

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        json_mode: bool = False,
    ) -> str:
        if not self._base_url or not self._model:
            raise LLMUnavailableError("OpenAI-compatible provider is not configured")

        payload: dict[str, Any] = {
            "model": self._model,
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        headers = {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}
        own = self._http_client is None
        client = self._http_client or httpx.Client(timeout=self._timeout)
        try:
            resp = client.post(
                f"{self._base_url}/chat/completions",
                json=payload,
                headers=headers,
            )
            resp.raise_for_status()
            data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                raise LLMUnavailableError("No choices in OpenAI-compatible response")
            return str(choices[0]["message"]["content"])
        except Exception as exc:
            raise LLMUnavailableError(f"OpenAI-compatible request failed: {exc}") from exc
        finally:
            if own:
                client.close()


def build_llm_provider(
    provider_name: str,
    *,
    ollama_base_url: str = "http://localhost:11434",
    ollama_model: str = "llama3.2:3b",
    openai_base_url: str = "",
    openai_api_key: str = "",
    openai_model: str = "",
) -> LLMProvider:
    """Instantiate configured LLMProvider from environment settings."""
    name = provider_name.strip().lower()
    if name == "ollama":
        return OllamaProvider(base_url=ollama_base_url, model=ollama_model)
    if name == "openai_compatible":
        return OpenAICompatibleProvider(
            base_url=openai_base_url,
            api_key=openai_api_key,
            model=openai_model,
        )
    return TemplateOnlyProvider()
