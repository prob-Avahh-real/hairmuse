"""测试辅助：脚本化 LLM 与 HTTP 冒烟工具。"""
from __future__ import annotations

import contextlib
import http.client
import json
import threading
from typing import Any

from hairmuse.core.agent import DEMO_PAYLOAD


def tool_call(name: str, args: dict[str, Any], text: str = "", call_id: str = "call_1") -> dict:
    return {
        "role": "assistant",
        "content": text,
        "tool_calls": [
            {
                "id": call_id,
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)},
            }
        ],
    }


def tool_calls(calls: list[tuple[str, dict[str, Any]]], text: str = "") -> dict:
    return {
        "role": "assistant",
        "content": text,
        "tool_calls": [
            {
                "id": f"call_{index}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)},
            }
            for index, (name, args) in enumerate(calls, 1)
        ],
    }


def say(text: str) -> dict:
    return {"role": "assistant", "content": text}


class FakeLLM:
    def __init__(self, script: list[dict]):
        self.script = list(script)
        self.requests: list[list[dict]] = []

    def chat(self, messages, *, tools=None, **kwargs):
        self.requests.append(messages)
        if not self.script:
            raise AssertionError("FakeLLM script exhausted")
        return self.script.pop(0), {"total_tokens": 0}


def happy_script() -> list[dict]:
    return [
        tool_call(
            "update_profile",
            {
                "patch": {
                    "texture": "straight",
                    "density": "fine",
                    "hair_length": "shoulder",
                    "min_length": "jaw",
                    "max_length": "collarbone",
                    "daily_minutes": 10,
                    "scalp": "oily",
                    "chemical": ["dye"],
                    "goals": ["显脸小", "好打理"],
                    "occasions": ["职场", "日常"],
                    "avoid": ["每天造型", "厚重刘海"],
                }
            },
            "收到，先记下发质和时间预算。",
        ),
        tool_call(
            "measure_face",
            {"length": 19.4, "width": 14.2, "forehead": 13.1, "jaw": 11.4, "jaw_angle": 116},
            "四个数据够了，我判定一下。",
        ),
        tool_call("recommend", {}, "给你三个结构不同的方向。"),
        tool_call("finish", {"summary": "先看法式短波波"}, "方案好了：先看第一个，再看沙龙沟通卡。"),
    ]


@contextlib.contextmanager
def running_server(llm=None):
    from hairmuse.server import make_server

    server = make_server("127.0.0.1", 0, llm=llm)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def http_json(port: int, method: str, path: str, payload: dict | None = None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"} if body else {}
    conn.request(method, path, body=body, headers=headers)
    response = conn.getresponse()
    raw = response.read()
    conn.close()
    content_type = response.getheader("Content-Type", "")
    if "application/json" in content_type:
        return response.status, json.loads(raw.decode("utf-8"))
    return response.status, raw.decode("utf-8", errors="replace")


__all__ = [
    "DEMO_PAYLOAD",
    "FakeLLM",
    "happy_script",
    "http_json",
    "running_server",
    "say",
    "tool_call",
    "tool_calls",
]
