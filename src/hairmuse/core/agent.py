"""咨询 Agent：工具集 + 可观测循环。

LLM 只负责访谈与表达；事实（脸型判定、分数、风险、沙龙卡）全部来自确定性工具。
每次工具调用都记录 trace，失败带 reason，不把失败包装成成功。
"""
from __future__ import annotations

import json
import secrets
import time
from dataclasses import dataclass, field
from typing import Any

from .brief import care_plan, salon_brief
from .faceshape import classify, face_weights
from .knowledge import KnowledgeError, get_style, search, styles as all_styles
from .profile import apply_patch, build_profile
from .prompts import SYSTEM_PROMPT
from .scoring import evaluate, recommend
from .types import (
    DENSITY_ZH,
    FACE_ZH,
    TEXTURE_ZH,
    AgentError,
    ConsultResult,
    HairMuseError,
    LLMError,
    Profile,
    ProfileError,
    StyleMatch,
)

MAX_ROUNDS = 8

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "update_profile",
            "description": (
                "写入用户画像。patch 可含：face_shape(oval/round/square/heart/diamond/oblong)、"
                "texture(straight/wavy/curly)、density(fine/medium/thick)、"
                "hair_length/min_length/max_length(ear/jaw/shoulder/collarbone/chest)、"
                "daily_minutes(0-180)、scalp(oily/normal/dry)、chemical(perm/dye/bleach/none)、"
                "goals、occasions、avoid、notes。也可传 measurements {length,width,forehead,jaw,jaw_angle}。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "patch": {
                        "type": "object",
                        "description": "要更新的字段；一次可以传多个。",
                    }
                },
                "required": ["patch"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "measure_face",
            "description": "用四个厘米测量值判定脸型。四项必须一次给全。",
            "parameters": {
                "type": "object",
                "properties": {
                    "length": {"type": "number", "description": "发际线中点到下巴尖"},
                    "width": {"type": "number", "description": "两侧颧骨最宽处"},
                    "forehead": {"type": "number", "description": "两侧额角宽度"},
                    "jaw": {"type": "number", "description": "两侧下颌角宽度"},
                    "jaw_angle": {"type": "number", "description": "可选，下颌角约 80-170 度"},
                },
                "required": ["length", "width", "forehead", "jaw"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_styles",
            "description": "检索候选发型（用于探索，不代替 recommend）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "关键词，如 刘海、锁骨、层次"},
                    "kind": {"type": "string", "enum": ["cut", "fringe", "styling"]},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 12},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "evaluate_style",
            "description": "按当前画像评估单个发型的分数、理由与硬冲突。",
            "parameters": {
                "type": "object",
                "properties": {"style_id": {"type": "string"}},
                "required": ["style_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recommend",
            "description": "生成 Top3 结构化推荐（含多样化约束）。画像必须已齐全。",
            "parameters": {
                "type": "object",
                "properties": {"count": {"type": "integer", "minimum": 1, "maximum": 5}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "salon_brief",
            "description": "生成某个发型的沙龙沟通卡与护理方案。",
            "parameters": {
                "type": "object",
                "properties": {"style_id": {"type": "string"}},
                "required": ["style_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "finish",
            "description": "确认方案已完成并结束本轮。必须先成功调用过 recommend。",
            "parameters": {
                "type": "object",
                "properties": {"summary": {"type": "string", "description": "给用户的一句话总结"}},
            },
        },
    },
]


def new_session_id() -> str:
    return f"{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}"


@dataclass
class ConsultSession:
    id: str = field(default_factory=new_session_id)
    profile: Profile = field(default_factory=Profile)
    messages: list[dict[str, Any]] = field(default_factory=list)
    result: ConsultResult | None = None
    finished: bool = False
    trace: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "profile": self.profile.summary(),
            "missing": self.profile.missing_for_recommend(),
            "finished": self.finished,
            "result": None if self.result is None else self.result.to_dict(),
            "trace": self.trace[-40:],
            "messages": [m for m in self.messages if m.get("role") != "system"][-30:],
        }


def _dump(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _weights_for(profile: Profile) -> dict[str, float]:
    if profile.measurements is not None:
        return face_weights(classify(profile.measurements))
    if profile.face_shape:
        return {profile.face_shape: 1.0}
    raise ValueError("缺少脸型判定")


def quick_copy(profile: Profile, result: ConsultResult) -> str:
    face = FACE_ZH.get(profile.face_shape or "", "你的脸型")
    texture = TEXTURE_ZH.get(profile.texture or "", "")
    density = DENSITY_ZH.get(profile.density or "", "")
    budget = f"每天 {profile.daily_minutes} 分钟" if profile.daily_minutes is not None else ""
    names = "、".join(f"{m.name}（{m.score:.0f}）" for m in result.matches)
    text = (
        f"按{face}、{texture}{density}和{budget}的预算，我给了三个方向：{names}。"
        "第一个最稳；另外两个分别在气质和容错上做取舍。"
        "点开每个方案的「沙龙沟通卡」，可以直接给发型师看。"
    )
    if any(m.compromise for m in result.matches):
        text += "注意：带「备选」标记的方案与你的条件有冲突，先解决冲突再考虑。"
    return text


class ConsultAgent:
    def __init__(self, llm: Any | None = None, catalog: list[dict[str, Any]] | None = None):
        self.llm = llm
        self.catalog = catalog if catalog is not None else all_styles()

    def new_session(self) -> ConsultSession:
        session = ConsultSession()
        session.messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        return session

    # ---------- 工具实现 ----------

    def _dispatch(self, session: ConsultSession, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "update_profile":
            patch = args.get("patch")
            if not isinstance(patch, dict):
                return {"ok": False, "reason": "patch 必须是对象"}
            try:
                accepted = apply_patch(session.profile, patch)
            except ProfileError as exc:
                return {
                    "ok": False,
                    "field": exc.field_name,
                    "reason": exc.reason,
                    "hint": exc.hint,
                }
            face: dict[str, Any] | None = None
            if session.profile.measurements is not None:
                report = classify(session.profile.measurements)
                face = {
                    "shape": report.shape,
                    "shape_zh": FACE_ZH[report.shape],
                    "confidence": round(report.confidence, 3),
                    "mixed": report.mixed,
                    "second": report.second,
                }
            return {
                "ok": True,
                "accepted": accepted,
                "face": face,
                "missing": session.profile.missing_for_recommend(),
            }

        if name == "measure_face":
            payload = {k: args.get(k) for k in ("length", "width", "forehead", "jaw", "jaw_angle")}
            try:
                apply_patch(session.profile, {"measurements": payload})
                report = classify(session.profile.measurements)  # type: ignore[arg-type]
            except ProfileError as exc:
                return {"ok": False, "field": exc.field_name, "reason": exc.reason, "hint": exc.hint}
            return {
                "ok": True,
                "shape": report.shape,
                "shape_zh": FACE_ZH[report.shape],
                "confidence": round(report.confidence, 3),
                "mixed": report.mixed,
                "second": report.second,
                "probs": {k: round(v, 3) for k, v in report.probs.items()},
                "notes": report.notes,
                "missing": session.profile.missing_for_recommend(),
            }

        if name == "search_styles":
            found = search(
                str(args.get("query", "")),
                kind=args.get("kind"),
                limit=int(args.get("limit", 8) or 8),
                catalog=self.catalog,
            )
            return {"ok": True, "count": len(found), "styles": found}

        if name == "evaluate_style":
            style_id = str(args.get("style_id", ""))
            try:
                style = get_style(style_id, self.catalog)
                missing = [
                    field_name
                    for field_name in ("texture", "density", "daily_minutes")
                    if getattr(session.profile, field_name) is None
                ]
                if not session.profile.face_shape and not session.profile.measurements:
                    missing.append("face")
                if missing:
                    return {"ok": False, "reason": "profile_incomplete", "missing": missing}
                match = evaluate(style, session.profile, _weights_for(session.profile))
            except (KnowledgeError, ValueError) as exc:
                return {"ok": False, "reason": str(exc)}
            return {
                "ok": True,
                "style_id": match.id,
                "name": match.name,
                "score": match.score,
                "breakdown": match.breakdown,
                "reasons": match.reasons,
                "risks": match.risks,
                "hard_conflicts": match.compromise_reasons,
            }

        if name == "recommend":
            count = int(args.get("count", 3) or 3)
            try:
                result = recommend(
                    session.profile, k=max(1, min(5, count)), catalog=self.catalog
                )
            except ValueError as exc:
                return {"ok": False, "reason": "profile_incomplete", "detail": str(exc)}
            session.result = result
            return {
                "ok": True,
                "note": result.note,
                "diversity_note": result.diversity_note,
                "matches": [
                    {
                        "id": m.id,
                        "name": m.name,
                        "score": m.score,
                        "compromise": m.compromise,
                        "reasons": m.reasons[:2],
                        "risks": m.risks[:1],
                    }
                    for m in result.matches
                ],
            }

        if name == "salon_brief":
            style_id = str(args.get("style_id", ""))
            try:
                style = get_style(style_id, self.catalog)
                match = evaluate(style, session.profile, _weights_for(session.profile))
            except (KnowledgeError, ValueError) as exc:
                return {"ok": False, "reason": str(exc)}
            brief = salon_brief(match, session.profile, session.result.face if session.result else None)
            return {"ok": True, "brief": brief, "care": care_plan(session.profile, match)}

        if name == "finish":
            if session.result is None or not session.result.matches:
                return {"ok": False, "reason": "no_result", "detail": "还没有成功推荐，不能结束"}
            session.finished = True
            return {"ok": True, "done": True}

        return {"ok": False, "reason": "unknown_tool", "detail": name}

    # ---------- 循环 ----------

    def chat(self, session: ConsultSession, text: str) -> dict[str, Any]:
        if self.llm is None:
            raise AgentError("llm_unconfigured", "没有可用的模型客户端")
        text = text.strip()
        if not text:
            raise AgentError("empty_input", "消息为空")
        session.messages.append({"role": "user", "content": text[:2000]})

        for _round in range(MAX_ROUNDS):
            message, usage = self.llm.chat(session.messages, tools=TOOLS)
            content = message.get("content") or ""
            calls = message.get("tool_calls") or []
            assistant_message: dict[str, Any] = {"role": "assistant", "content": content}
            if calls:
                assistant_message["tool_calls"] = calls
            session.messages.append(assistant_message)
            if not calls:
                return {
                    "reply": content.strip(),
                    "result": None if session.result is None else session.result.to_dict(),
                    "finished": session.finished,
                    "usage": usage,
                    "session": session.to_dict(),
                }

            for call in calls:
                call_id = call.get("id", "")
                fn = call.get("function", {}) or {}
                name = fn.get("name", "")
                raw_args = fn.get("arguments") or "{}"
                try:
                    args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                except (json.JSONDecodeError, TypeError):
                    args = {}
                    observed: dict[str, Any] = {"ok": False, "reason": "bad_arguments"}
                else:
                    try:
                        observed = self._dispatch(session, name, args)
                    except HairMuseError as exc:
                        observed = {"ok": False, "reason": "tool_error", "detail": str(exc)}
                    except Exception as exc:  # 可观测，不静默
                        observed = {
                            "ok": False,
                            "reason": "internal_error",
                            "detail": f"{type(exc).__name__}: {exc}",
                        }
                session.trace.append(
                    {"tool": name, "args": args, "ok": bool(observed.get("ok"))}
                )
                session.messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "content": _dump(observed),
                    }
                )

            if session.finished:
                reply = content.strip() or self._fallback_summary(session)
                return {
                    "reply": reply,
                    "result": None if session.result is None else session.result.to_dict(),
                    "finished": True,
                    "usage": usage,
                    "session": session.to_dict(),
                }

        raise AgentError("max_rounds", f"超过 {MAX_ROUNDS} 轮仍未给出结论")

    def _fallback_summary(self, session: ConsultSession) -> str:
        if session.result is None:
            return "我还需要一点信息才能给出方案。"
        return quick_copy(session.profile, session.result)


def quick_consult(payload: dict[str, Any] | Profile, catalog: list[dict[str, Any]] | None = None) -> ConsultResult:
    """无 LLM 的表单路径：一次算完，和 agent 走同一套引擎。

    接受 dict（Web/CLI 表单）或已构造的 Profile（CLI 内部），避免把派生字段
    （如 face_source）再喂回校验器。
    """
    if isinstance(payload, Profile):
        profile = payload
    else:
        profile = build_profile({k: v for k, v in payload.items() if v not in (None, "", [])})
    result = recommend(profile, catalog=catalog)
    result.llm_copy = quick_copy(profile, result)
    return result


DEMO_PAYLOAD: dict[str, Any] = {
    "measurements": {
        "length": 19.4,
        "width": 14.2,
        "forehead": 13.1,
        "jaw": 11.4,
        "jaw_angle": 116,
    },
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
