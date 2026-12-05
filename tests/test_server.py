import json

import pytest

from hairmuse.core.llm import LLMError

from helpers import DEMO_PAYLOAD, FakeLLM, http_json, running_server, tool_call, tool_calls


def test_health_static_and_styles(monkeypatch):
    import hairmuse.server as server_module
    from hairmuse.core.types import LLMError

    def no_key():
        raise LLMError("api_key 缺失")

    monkeypatch.setattr(server_module, "resolve_api_key", no_key)
    with running_server() as port:
        status, data = http_json(port, "GET", "/api/health")
        assert status == 200
        assert data["ok"] is True
        assert data["styles"] >= 24
        assert data["llm_configured"] is False

        status, html = http_json(port, "GET", "/")
        assert status == 200
        assert "HairMuse" in html
        assert "/app.js" in html
        assert "/miniview.js" in html

        status, mv_js = http_json(port, "GET", "/miniview.js")
        assert status == 200
        assert "下滑收起" in mv_js

        status, css = http_json(port, "GET", "/card.css")
        assert status == 200
        assert "--accent" in css

        status, data = http_json(port, "GET", "/api/styles")
        assert status == 200
        assert len(data["styles"]) >= 24


def test_health_reports_configured_key(monkeypatch):
    import hairmuse.server as server_module

    monkeypatch.setattr(server_module, "resolve_api_key", lambda: "test-key")
    with running_server() as port:
        status, data = http_json(port, "GET", "/api/health")
        assert status == 200
        assert data["llm_configured"] is True


def test_quick_endpoint_returns_card_and_markdown():
    with running_server() as port:
        status, data = http_json(port, "POST", "/api/quick", {"profile": DEMO_PAYLOAD})
        assert status == 200
        assert data["ok"] is True
        assert len(data["result"]["matches"]) == 3
        assert "沙龙沟通卡" in data["card_html"]
        assert "为什么适合你" in data["card_html"]
        assert "HairMuse 发型方案" in data["markdown"]


def test_quick_endpoint_rejects_bad_profile():
    with running_server() as port:
        status, data = http_json(
            port, "POST", "/api/quick", {"profile": {"texture": "wavy", "daily_minutes": 999}}
        )
        assert status == 422
        assert data["ok"] is False
        assert data["reason"] == "consult_failed"
        assert "daily_minutes" in json.dumps(data, ensure_ascii=False)


def test_watch_view_renders():
    with running_server() as port:
        status, html = http_json(port, "GET", "/watch")
        assert status == 200
        assert "watch-name" in html
        assert "HAIRMUSE" in html


def test_unknown_endpoint_returns_json_404():
    with running_server() as port:
        status, data = http_json(port, "GET", "/api/nope")
        assert status == 404
        assert data["ok"] is False
        status, data = http_json(port, "GET", "/definitely-missing")
        assert status == 404


def test_bad_json_body_is_400():
    import http.client

    with running_server() as port:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request(
            "POST",
            "/api/quick",
            body=b"{not json",
            headers={"Content-Type": "application/json", "Content-Length": "9"},
        )
        response = conn.getresponse()
        assert response.status == 400
        conn.close()


def test_chat_without_llm_is_503(monkeypatch):
    import hairmuse.core.llm as llm_module

    def no_key():
        raise LLMError("api_key 缺失")

    monkeypatch.setattr(llm_module, "resolve_api_key", no_key)
    with running_server() as port:
        status, data = http_json(
            port, "POST", "/api/chat", {"message": "你好"}
        )
        assert status == 503
        assert data["ok"] is False
        assert data["reason"] == "llm_unavailable"


def test_chat_with_fake_llm_flows_to_card():
    script = [
        tool_calls(
            [
                (
                    "update_profile",
                    {
                        "patch": {
                            "face_shape": "round",
                            "texture": "wavy",
                            "density": "medium",
                            "hair_length": "collarbone",
                            "daily_minutes": 12,
                            "goals": ["显脸小"],
                            "occasions": ["日常"],
                        }
                    },
                ),
                ("recommend", {}),
            ],
            "先按这些条件算一版。",
        ),
        tool_call("finish", {}, "三个方向都给你了，重点看第一个。"),
    ]
    with running_server(llm=FakeLLM(script)) as port:
        status, data = http_json(port, "POST", "/api/chat", {"message": "圆脸，微卷，12 分钟"})
        assert status == 200
        assert data["ok"] is True
        assert data["reply"].startswith("三个方向")
        assert data["session_id"]
        assert "沙龙沟通卡" in data["card_html"]

        status, session = http_json(port, "GET", f"/api/sessions/{data['session_id']}")
        assert status == 200
        assert session["session"]["finished"] is True
        assert len(session["session"]["result"]["matches"]) == 3


def test_session_endpoint_creates_id():
    with running_server() as port:
        status, data = http_json(port, "POST", "/api/session", {})
        assert status == 200
        assert data["session_id"]
