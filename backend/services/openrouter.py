"""OpenRouter chat completions client."""

import time
from typing import Any

import requests

from backend.config import get_settings
from backend.schemas import Source
from backend.services.interfaces import LLMResponse

URL = "https://openrouter.ai/api/v1/chat/completions"
RETRY_STATUSES = {408, 429, 500, 502, 503, 504}


class LLMError(RuntimeError):
    pass


class OpenRouterClient:
    def __init__(self, api_key: str | None = None, timeout: float = 300, retries: int = 2, sleep=time.sleep):
        self.api_key = api_key or get_settings().openrouter_api_key
        self.timeout, self.retries, self.sleep = timeout, retries, sleep

    def chat(
        self,
        model: str,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int = 8000,
        json_schema: dict[str, Any] | None = None,
        web_search: bool = False,
    ) -> LLMResponse:
        if not self.api_key:
            raise LLMError("OPENROUTER_API_KEY is not set")
        payload: dict[str, Any] = {"model": model, "messages": messages, "max_tokens": max_tokens}
        if json_schema:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "answer", "strict": True, "schema": json_schema},
            }
            payload["provider"] = {"require_parameters": True}
        if web_search:
            payload["tools"] = [
                {"type": "openrouter:web_search", "parameters": {"max_uses": 4, "max_results": 5}}
            ]
        return self._parse(self._post(payload), model)

    def _post(self, payload: dict) -> dict:
        for attempt in range(self.retries + 1):
            last = attempt == self.retries
            try:
                response = requests.post(
                    URL, headers={"Authorization": f"Bearer {self.api_key}"}, json=payload, timeout=self.timeout
                )
            except (requests.ConnectionError, requests.Timeout) as exc:
                if last:
                    raise LLMError(f"OpenRouter unreachable: {exc}") from exc
            else:
                if response.status_code == 200:
                    return response.json()
                if last or response.status_code not in RETRY_STATUSES:
                    raise LLMError(f"OpenRouter HTTP {response.status_code}: {response.text[:300]}")
            self.sleep(2 ** (attempt + 1))
        raise AssertionError("unreachable")

    @staticmethod
    def _parse(data: dict, model: str) -> LLMResponse:
        # Provider failures can arrive inside a 200 response.
        error = data.get("error") or (data.get("choices") or [{}])[0].get("error")
        if error:
            raise LLMError(f"{model}: {error.get('message', error)}")
        if not data.get("choices"):
            raise LLMError(f"{model}: response had no choices")
        choice = data["choices"][0]
        content = choice["message"].get("content")
        if choice.get("finish_reason") == "length":
            raise LLMError(f"{model}: answer was cut off at max_tokens")
        if not content:
            raise LLMError(f"{model}: empty answer (finish_reason={choice.get('finish_reason')})")
        cited = {
            a["url_citation"]["url"]: a["url_citation"].get("title") or ""
            for a in choice["message"].get("annotations") or []
            if a.get("type") == "url_citation"
        }
        usage = data.get("usage") or {}
        return LLMResponse(
            content=content,
            model=data.get("model", model),
            sources=[Source(url=u, title=t) for u, t in cited.items()],
            web_searches=(usage.get("server_tool_use_details") or {}).get("web_search_requests") or 0,
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
            cost_usd=usage.get("cost") or 0,
        )
