from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol


class LLMError(Exception):
    def __init__(self, message: str, *, status: int | None = None, detail: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.detail = detail


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass
class AssistantMessage:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)
    usage: dict[str, Any] = field(default_factory=dict)


class LLMClient(Protocol):
    model: str

    def chat(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AssistantMessage:
        ...


class OpenAICompatibleLLM:
    """Minimal OpenAI-compatible chat-completions client (DeepSeek by default)."""

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://api.deepseek.com",
        model: str = "deepseek-chat",
        timeout: float = 60.0,
        temperature: float = 0.2,
        max_tokens: int = 2000,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url
        self.model = model
        self.timeout = timeout
        self.temperature = temperature
        self.max_tokens = max_tokens

    @classmethod
    def from_env(cls) -> "OpenAICompatibleLLM":
        api_key = os.getenv("DEEPSEEK_API_KEY") or os.getenv("LLM_API_KEY") or ""
        if not api_key:
            raise LLMError("未配置 DEEPSEEK_API_KEY（或 LLM_API_KEY），无法调用模型")
        try:
            timeout = float(os.getenv("LLM_TIMEOUT", "60"))
            temperature = float(os.getenv("LLM_TEMPERATURE", "0.2"))
            max_tokens = int(os.getenv("LLM_MAX_TOKENS", "2000"))
        except ValueError as exc:
            raise LLMError(
                "LLM_TIMEOUT、LLM_TEMPERATURE、LLM_MAX_TOKENS 必须是数字"
            ) from exc
        return cls(
            api_key=api_key,
            base_url=os.getenv("LLM_BASE_URL", "https://api.deepseek.com"),
            model=os.getenv("LLM_MODEL", "deepseek-chat"),
            timeout=timeout,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    def _endpoint(self) -> str:
        base = self.base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return base + "/chat/completions"

    def _clean_tools(self, tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Deep-copy tool schemas and drop metadata some providers reject."""
        cleaned: list[dict[str, Any]] = []
        for tool in tools:
            data = json.loads(json.dumps(tool, ensure_ascii=False))
            parameters = data.get("function", {}).get("parameters")
            if isinstance(parameters, dict):
                parameters.pop("$schema", None)
                parameters.pop("$id", None)
            cleaned.append(data)
        return cleaned

    def chat(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AssistantMessage:
        body = {
            "model": self.model,
            "messages": messages,
            "tools": self._clean_tools(tools),
            "tool_choice": "auto",
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "stream": False,
        }
        request = urllib.request.Request(
            self._endpoint(),
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:1000]
            raise LLMError(
                f"模型接口返回 HTTP {exc.code}", status=exc.code, detail=detail
            ) from exc
        except urllib.error.URLError as exc:
            raise LLMError(f"无法连接模型接口：{exc.reason}") from exc
        except TimeoutError as exc:
            raise LLMError("模型接口调用超时") from exc
        except json.JSONDecodeError as exc:
            raise LLMError("模型返回的不是合法 JSON") from exc

        try:
            message = raw["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("模型返回格式异常", detail=str(raw)[:1000]) from exc

        content = message.get("content")
        if isinstance(content, list):
            content = "".join(
                part.get("text", "")
                for part in content
                if isinstance(part, dict)
            )

        tool_calls: list[ToolCall] = []
        for index, call in enumerate(message.get("tool_calls") or []):
            function = call.get("function") or {}
            arguments = function.get("arguments", "{}")
            if not isinstance(arguments, str):
                arguments = json.dumps(arguments, ensure_ascii=False)
            tool_calls.append(
                ToolCall(
                    id=call.get("id") or f"call_{index}",
                    name=function.get("name", ""),
                    arguments=arguments,
                )
            )

        return AssistantMessage(
            content=content,
            tool_calls=tool_calls,
            raw=raw,
            usage=raw.get("usage") or {},
        )
