import json
import urllib.error
import urllib.request

import pytest

from hairmuse.core.agent import ConsultAgent, quick_copy
from hairmuse.core.llm import LLM
from hairmuse.core.types import AgentError, LLMError

from helpers import FakeLLM, happy_script, say, tool_call, tool_calls


def test_agent_full_flow_produces_card_ready_result():
    llm = FakeLLM(happy_script())
    agent = ConsultAgent(llm=llm)
    session = agent.new_session()
    turn = agent.chat(session, "我细软发，只有十分钟，别给我每天要造型的")

    assert turn["finished"] is True
    assert turn["reply"].startswith("方案好了")
    assert [item["tool"] for item in session.trace] == [
        "update_profile",
        "measure_face",
        "recommend",
        "finish",
    ]
    assert all(item["ok"] for item in session.trace)
    assert session.result is not None
    assert len(turn["result"]["matches"]) == 3
    assert session.profile.face_source == "measured"
    assert session.profile.texture == "straight"
    assert len(llm.requests) == 4


def test_agent_sends_tools_and_system_prompt():
    llm = FakeLLM(happy_script())
    agent = ConsultAgent(llm=llm)
    session = agent.new_session()
    agent.chat(session, "hi")
    first_request = llm.requests[0]
    assert first_request[0]["role"] == "system"
    assert "缪斯" in first_request[0]["content"]
    assert any(message["role"] == "assistant" for message in session.messages)


def test_tool_error_is_observable_not_faked():
    llm = FakeLLM(
        [
            tool_call("update_profile", {"patch": {"daily_minutes": 999}}),
            say("每天最多 120 分钟，你说个实际数？"),
        ]
    )
    agent = ConsultAgent(llm=llm)
    session = agent.new_session()
    turn = agent.chat(session, "每天 999 分钟")
    assert turn["reply"].startswith("每天最多")
    assert session.trace[0]["ok"] is False
    tool_messages = [m for m in session.messages if m["role"] == "tool"]
    assert "超出范围" in tool_messages[0]["content"]
    assert session.result is None


def test_finish_without_recommend_fails():
    llm = FakeLLM(
        [
            tool_call("finish", {}),
            say("还差一点信息，先告诉我发质。"),
        ]
    )
    agent = ConsultAgent(llm=llm)
    session = agent.new_session()
    turn = agent.chat(session, "直接结束吧")
    assert session.finished is False
    assert session.trace[0]["ok"] is False
    tool_message = [m for m in session.messages if m["role"] == "tool"][0]
    assert "no_result" in tool_message["content"]
    assert turn["reply"].startswith("还差一点")


def test_unknown_tool_is_reported():
    llm = FakeLLM([tool_call("delete_everything", {}), say("没有这个工具。")])
    agent = ConsultAgent(llm=llm)
    session = agent.new_session()
    agent.chat(session, "试试")
    assert session.trace[0]["ok"] is False
    tool_message = [m for m in session.messages if m["role"] == "tool"][0]
    assert "unknown_tool" in tool_message["content"]


def test_max_rounds_stops_instead_of_spinning():
    llm = FakeLLM([tool_call("search_styles", {"query": "刘海"}) for _ in range(10)])
    agent = ConsultAgent(llm=llm)
    session = agent.new_session()
    with pytest.raises(AgentError) as exc:
        agent.chat(session, "一直查")
    assert exc.value.reason == "max_rounds"
    assert len(session.trace) == 8


def test_recommend_before_profile_is_complete_returns_reason():
    llm = FakeLLM(
        [
            tool_call("recommend", {}),
            say("先把发质和预算告诉我。"),
        ]
    )
    agent = ConsultAgent(llm=llm)
    session = agent.new_session()
    agent.chat(session, "直接推荐")
    tool_message = [m for m in session.messages if m["role"] == "tool"][0]
    payload = json.loads(tool_message["content"])
    assert payload["ok"] is False
    assert payload["reason"] == "profile_incomplete"


def test_empty_model_content_raises_llm_error(monkeypatch):
    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(self.payload).encode("utf-8")

    def fake_urlopen(request, timeout=60):
        return FakeResponse(
            {
                "choices": [
                    {"message": {"content": ""}, "finish_reason": "stop"}
                ]
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    llm = LLM(api_key="test-key")
    with pytest.raises(LLMError) as exc:
        llm.chat([{"role": "user", "content": "hi"}])
    assert exc.value.transient is True
    assert "空回复" in str(exc.value)


def test_http_400_is_not_retried(monkeypatch):
    import urllib.error

    calls = {"n": 0}

    def boom(request, timeout=60):
        calls["n"] += 1
        raise urllib.error.HTTPError(request.full_url, 400, "bad", {}, None)

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    llm = LLM(api_key="test-key")
    with pytest.raises(LLMError) as exc:
        llm.chat([{"role": "user", "content": "hi"}], retries=2)
    assert exc.value.transient is False
    assert calls["n"] == 1


def test_quick_copy_names_all_three():
    from hairmuse.core.agent import DEMO_PAYLOAD, quick_consult

    result = quick_consult(DEMO_PAYLOAD)
    text = quick_copy(result.profile, result)
    for match in result.matches:
        assert match.name in text


def test_quick_consult_accepts_profile_object():
    """CLI 传 Profile 对象时不能把派生字段 face_source 再喂回校验器。"""
    from hairmuse.core.agent import DEMO_PAYLOAD, quick_consult
    from hairmuse.core.profile import build_profile

    profile = build_profile(DEMO_PAYLOAD)
    from_dict = quick_consult(DEMO_PAYLOAD)
    from_profile = quick_consult(profile)
    assert [m.id for m in from_dict.matches] == [m.id for m in from_profile.matches]
    assert from_profile.profile.face_source == "measured"


def test_profile_summary_round_trips():
    """demo --json 导出的 profile 应能直接再导入（含 face_source 派生字段）。"""
    from hairmuse.core.agent import DEMO_PAYLOAD, quick_consult
    from hairmuse.core.profile import build_profile

    result = quick_consult(DEMO_PAYLOAD)
    rebuilt = build_profile(result.profile.summary())
    assert rebuilt.face_shape == result.profile.face_shape
    assert rebuilt.face_source == "measured"
    assert rebuilt.measurements is not None
    again = quick_consult(rebuilt)
    assert [m.id for m in again.matches] == [m.id for m in result.matches]
