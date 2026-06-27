"""Pluggable LLM providers for AI-assisted analysis features."""

from __future__ import annotations

import json
import logging
import os
from abc import ABC, abstractmethod
from typing import Any, AsyncIterator, Dict, List, Optional

import httpx

logger = logging.getLogger(__name__)

DEFAULT_ANTHROPIC_MODEL = "claude-3-5-haiku-latest"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
DEFAULT_OLLAMA_MODEL = "llama3.2"


class LLMProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def complete(
        self,
        prompt: str,
        *,
        max_tokens: int = 700,
        temperature: float = 0,
        system: Optional[str] = None,
    ) -> str:
        ...

    @abstractmethod
    async def stream(
        self,
        prompt: str,
        *,
        max_tokens: int = 700,
        temperature: float = 0,
        system: Optional[str] = None,
    ) -> AsyncIterator[str]:
        ...

    def is_configured(self) -> bool:
        return True


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self) -> None:
        self.api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
        self.model = os.getenv("ANTHROPIC_MODEL", DEFAULT_ANTHROPIC_MODEL)

    def is_configured(self) -> bool:
        return bool(self.api_key)

    async def complete(
        self,
        prompt: str,
        *,
        max_tokens: int = 700,
        temperature: float = 0,
        system: Optional[str] = None,
    ) -> str:
        from anthropic import AsyncAnthropic

        client = AsyncAnthropic(api_key=self.api_key)
        kwargs: Dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system:
            kwargs["system"] = system
        response = await client.messages.create(**kwargs)
        return "".join(block.text for block in response.content if hasattr(block, "text"))

    async def stream(
        self,
        prompt: str,
        *,
        max_tokens: int = 700,
        temperature: float = 0,
        system: Optional[str] = None,
    ) -> AsyncIterator[str]:
        from anthropic import AsyncAnthropic

        client = AsyncAnthropic(api_key=self.api_key)
        kwargs: Dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system:
            kwargs["system"] = system
        async with client.messages.stream(**kwargs) as stream:
            async for text in stream.text_stream:
                if text:
                    yield text


class OpenAIProvider(LLMProvider):
    name = "openai"

    def __init__(self) -> None:
        self.api_key = os.getenv("OPENAI_API_KEY", "").strip()
        self.model = os.getenv("OPENAI_MODEL", DEFAULT_OPENAI_MODEL)
        self.base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")

    def is_configured(self) -> bool:
        return bool(self.api_key)

    async def complete(
        self,
        prompt: str,
        *,
        max_tokens: int = 700,
        temperature: float = 0,
        system: Optional[str] = None,
    ) -> str:
        messages: List[Dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "model": self.model,
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                    "messages": messages,
                },
            )
            response.raise_for_status()
            data = response.json()
            return data["choices"][0]["message"]["content"]

    async def stream(
        self,
        prompt: str,
        *,
        max_tokens: int = 700,
        temperature: float = 0,
        system: Optional[str] = None,
    ) -> AsyncIterator[str]:
        messages: List[Dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        async with httpx.AsyncClient(timeout=120.0) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "model": self.model,
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                    "stream": True,
                    "messages": messages,
                },
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    payload = line[6:].strip()
                    if payload == "[DONE]":
                        break
                    try:
                        chunk = json.loads(payload)
                        delta = chunk["choices"][0].get("delta", {})
                        text = delta.get("content")
                        if text:
                            yield text
                    except (json.JSONDecodeError, KeyError, IndexError):
                        continue


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(self) -> None:
        self.base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
        self.model = os.getenv("OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL)

    def is_configured(self) -> bool:
        return True

    async def _chat(
        self,
        prompt: str,
        *,
        max_tokens: int,
        temperature: float,
        system: Optional[str],
        stream: bool,
    ):
        messages: List[Dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        async with httpx.AsyncClient(timeout=180.0) as client:
            return await client.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model,
                    "messages": messages,
                    "stream": stream,
                    "options": {"temperature": temperature, "num_predict": max_tokens},
                },
            )

    async def complete(
        self,
        prompt: str,
        *,
        max_tokens: int = 700,
        temperature: float = 0,
        system: Optional[str] = None,
    ) -> str:
        response = await self._chat(
            prompt,
            max_tokens=max_tokens,
            temperature=temperature,
            system=system,
            stream=False,
        )
        response.raise_for_status()
        return response.json().get("message", {}).get("content", "")

    async def stream(
        self,
        prompt: str,
        *,
        max_tokens: int = 700,
        temperature: float = 0,
        system: Optional[str] = None,
    ) -> AsyncIterator[str]:
        async with httpx.AsyncClient(timeout=180.0) as client:
            messages: List[Dict[str, str]] = []
            if system:
                messages.append({"role": "system", "content": system})
            messages.append({"role": "user", "content": prompt})

            async with client.stream(
                "POST",
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model,
                    "messages": messages,
                    "stream": True,
                    "options": {"temperature": temperature, "num_predict": max_tokens},
                },
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        chunk = json.loads(line)
                        text = chunk.get("message", {}).get("content")
                        if text:
                            yield text
                        if chunk.get("done"):
                            break
                    except json.JSONDecodeError:
                        continue


_PROVIDERS: Dict[str, type[LLMProvider]] = {
    "anthropic": AnthropicProvider,
    "openai": OpenAIProvider,
    "ollama": OllamaProvider,
}


def get_llm_provider(name: Optional[str] = None) -> LLMProvider:
    provider_name = (name or os.getenv("LLM_PROVIDER", "anthropic")).strip().lower()
    cls = _PROVIDERS.get(provider_name, AnthropicProvider)
    return cls()


def list_llm_providers() -> List[Dict[str, Any]]:
    configured = get_llm_provider()
    items = []
    for key, cls in _PROVIDERS.items():
        provider = cls()
        items.append(
            {
                "id": key,
                "name": key.capitalize(),
                "configured": provider.is_configured(),
                "model": getattr(provider, "model", None),
                "active": key == configured.name,
            }
        )
    return items


def provider_error_message(provider: LLMProvider) -> str:
    if provider.name == "anthropic":
        return "ANTHROPIC_API_KEY is not configured. Add it to backend/.env or set LLM_PROVIDER=ollama for local models."
    if provider.name == "openai":
        return "OPENAI_API_KEY is not configured. Add it to backend/.env or set LLM_PROVIDER=ollama for local models."
    return f"LLM provider '{provider.name}' is not reachable. Check OLLAMA_BASE_URL and that Ollama is running."
