"""Minimal OpenAI-compatible model adapter for the self-built Dovish Agent."""
from __future__ import annotations

from typing import Any

import requests

from app.core.config import get_settings


class AgentLLMError(RuntimeError):
    pass


class DeepSeekChatClient:
    def __init__(self) -> None:
        settings = get_settings()
        self.api_key = settings.deepseek_api_key
        self.base_url = settings.deepseek_base_url
        self.model = settings.deepseek_model

    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]],
        *, response_format: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not self.api_key:
            raise AgentLLMError("DEEPSEEK_API_KEY 未配置，无法启动模型推理")
        payload: dict[str, Any] = {"model": self.model, "messages": messages, "temperature": 0.1, "max_tokens": 4096}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        if response_format:
            payload["response_format"] = response_format
        try:
            response = requests.post(
                self.base_url + "/chat/completions",
                headers={"Authorization": "Bearer " + self.api_key, "Content-Type": "application/json"},
                json=payload,
                timeout=90,
            )
        except requests.RequestException as exc:
            raise AgentLLMError(f"模型请求失败: {type(exc).__name__}") from exc
        if not response.ok:
            try:
                detail = response.json().get("error", {}).get("message", "")
            except ValueError:
                detail = response.text[:300]
            raise AgentLLMError(f"模型接口 HTTP {response.status_code}: {detail}")
        payload = response.json()
        choices = payload.get("choices") or []
        if not choices or not isinstance(choices[0].get("message"), dict):
            raise AgentLLMError("模型响应缺少 choices[0].message")
        return choices[0]["message"]
