"""DeepSeek OpenAI 兼容客户端：stdlib urllib，零运行时依赖。

支持 function calling；空回复（推理模型把预算耗在 reasoning 上）必须显式抛错，
绝不把空串交给上层「修复」。
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Any

from .types import LLMError

_ENV_KEYS = ("HAIRMUSE_API_KEY", "DEEPSEEK_API_KEY")
_HERMES_ENV = os.path.expanduser("~/.hermes/.env")

DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = os.environ.get("HAIRMUSE_MODEL", "deepseek-flash")


def resolve_api_key() -> str:
    """显式 env → ~/.hermes/.env 行扫描。绝不打印 key。"""
    for name in _ENV_KEYS:
        if os.environ.get(name):
            return os.environ[name]
    if os.path.isfile(_HERMES_ENV):
        try:
            with open(_HERMES_ENV, encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    for name in _ENV_KEYS:
                        if line.startswith(name + "="):
                            value = line.split("=", 1)[1].strip().strip("'\"")
                            if value:
                                return value
        except OSError:
            pass
    raise LLMError("api_key 缺失：设置 DEEPSEEK_API_KEY，或写入 ~/.hermes/.env")


class LLM:
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str = DEFAULT_BASE_URL,
        model: str = DEFAULT_MODEL,
        timeout: float = 60.0,
    ):
        self.api_key = api_key or resolve_api_key()
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float = 0.6,
        max_tokens: int = 4096,
        tools: list[dict[str, Any]] | None = None,
        retries: int = 2,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """返回 (assistant_message, usage)。有界重试只针对瞬时故障。"""
        attempt = 0
        while True:
            temp = temperature if attempt == 0 else max(0.2, temperature - 0.3)
            try:
                return self._once(messages, temperature=temp, max_tokens=max_tokens, tools=tools)
            except LLMError as exc:
                if not exc.transient or attempt >= retries:
                    raise
                attempt += 1
                time.sleep(0.8 * attempt)

    def _once(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float,
        max_tokens: int,
        tools: list[dict[str, Any]] | None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            transient = exc.code in (408, 425, 429, 500, 502, 503, 504)
            raise LLMError(f"HTTP {exc.code}", status=exc.code, transient=transient) from exc
        except urllib.error.URLError as exc:
            raise LLMError(f"网络错误: {exc.reason}", transient=True) from exc
        except (json.JSONDecodeError, KeyError) as exc:
            raise LLMError(f"响应解析失败: {exc}") from exc

        try:
            choice = data["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError) as exc:
            raise LLMError("响应缺少 choices[0].message") from exc
        content = message.get("content")
        tool_calls = message.get("tool_calls") or []
        finish = choice.get("finish_reason")
        if (not isinstance(content, str) or not content.strip()) and not tool_calls:
            reason = f"（finish_reason={finish}）" if finish else ""
            raise LLMError(f"模型返回空回复{reason}", transient=(finish == "stop"))
        return message, data.get("usage", {})
