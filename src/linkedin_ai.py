"""OpenRouter AI client for content generation.

Uses configurable models (free tier by default).
Interface mirrors OpenAI SDK for easy drop-in.
"""

from __future__ import annotations

import os

from openai import OpenAI


class OpenRouterClient:
    """Minimal OpenAI-compatible client for OpenRouter."""

    def __init__(self, api_key: str | None = None, model: str | None = None):
        self.api_key = api_key or os.getenv("OPENROUTER_API_KEY")
        if not self.api_key:
            raise ValueError("OPENROUTER_API_KEY not set in environment")
        self.model = model or os.getenv("LINKEDIN_AI_MODEL", "deepseek/deepseek-v4-flash")
        self.client = OpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=self.api_key,
            default_headers={
                "HTTP-Referer": "https://github.com/your-username/FeedFunnel",
                "X-Title": "FeedFunnel",
            },
        )
        self.messages = self._Messages(self)

    class _Messages:
        def __init__(self, client: OpenRouterClient):
            self._client = client

        def create(
            self,
            model: str | None = None,
            max_tokens: int = 150,
            system: str = "",
            messages: list[dict] | None = None,
            temperature: float = 0.75,
        ) -> _Response:
            model = model or self._client.model
            resp = self._client.client.chat.completions.create(
                model=model,
                messages=[{"role": "system", "content": system}] + (messages or []),
                max_tokens=max_tokens,
                temperature=temperature,
                top_p=0.9,
            )
            text = resp.choices[0].message.content.strip()
            return _Response(text)


class _Response:
    def __init__(self, text: str):
        self.content = [_ContentWrapper(text)]


class _ContentWrapper:
    def __init__(self, text: str):
        self.text = text