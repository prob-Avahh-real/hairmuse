"""匹配打分：硬约束（可解释排除）→ 软打分 → 结构多样化选择。

设计原则：
- 事实归引擎，语言归模型。分数与理由必须可复现、可测试。
- 排除必须带 reason，禁止悄悄丢弃或把强冲突方案当推荐。
- Top3 必须结构不同（family 不重复），避免「三个同款」。
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Iterable

from .faceshape import classify, face_weights
from .knowledge import band_index, styles as default_styles
from .types import (
    FACE_TRAITS,
    FACE_ZH,
    TEXTURE_ZH,
    DENSITY_ZH,
    ConsultResult,
    FaceReport,
    Profile,
    StyleMatch,
)

# 软打分权重（raw 分 × 0.5 后映射到 50 分基准）
W_FACE = 18.0
W_TEXTURE = 10.0
W_DENSITY = 8.0
W_GOAL = 6.0
GOAL_CAP = 12.0
W_OCCASION = 4.0
W_SCOPE = 6.0
W_MAINTENANCE_OK = 4.0
W_MAINTENANCE_OVER = 6.0
W_HEAT = 8.0
W_RISK = 2.0
RISK_CAP = 6.0
SCORE_SCALE = 0.5

FACE_REASON = {
    "round": "纵向线条和侧向留量一起把脸收窄，不靠遮",
    "square": "柔化下颌转角，避免一条水平线卡在最宽处",
    "heart": "在下颌附近补量，平衡偏宽的额头",
    "diamond": "打开额头与下颌两侧，弱化颧骨最宽点",
    "oblong": "横向宽度和刘海一起截断纵向线条",
    "oval": "顺着均衡比例放大优点，不需要额外修正",
}
TEXTURE_REASON = {
    "straight": "直发能把轮廓线条做干净",
    "wavy": "微卷的走向和这个层次同向，不需要硬拉直",
    "curly": "按卷度修剪，不会把卷形剪断",
}
DENSITY_REASON = {
    "fine": "低层次保留厚度，避免越打薄越贴",
    "medium": "层次与厚度都在可控范围",
    "thick": "内部去量，剪完不再显头大",
}


def _avg_fit(table: dict[str, int], weights: dict[str, float]) -> float:
    return round(sum(table.get(shape, 0) * weight for shape, weight in weights.items()), 4)


def _avoid_rules(style: dict[str, Any]) -> set[str]:
    """把用户说的「不想要」翻译成结构化条件；新增避雷项只需加一条。"""
    rules: set[str] = set()
    if style["heat_required"] >= 2:
        rules.add("每天造型")
    if style["family"] in ("curls", "waves"):
        rules.add("烫发")
    if style["bangs"] == "full":
        rules.add("厚重刘海")
    if style["length_band"] == "ear":
        rules.add("超短")
    if style["id"] == "slick-back":
        rules.add("露额头")
    if style["maintenance_min"] > 12:
        rules.add("高维护")
    if style["volume"] <= 0 and style["length_band"] in ("ear", "jaw"):
        rules.add("贴头皮")
    return rules


def hard_reasons(style: dict[str, Any], profile: Profile, face_w: float) -> list[str]:
    """返回全部硬冲突 reason；空数组表示可用。"""
    reasons: list[str] = []
    if face_w <= -1.5:
        reasons.append("face_mismatch")
    if style["texture_fit"].get(profile.texture or "", 0) <= -2:
        reasons.append("texture_mismatch")
    if style["density_fit"].get(profile.density or "", 0) <= -2:
        reasons.append("density_mismatch")
    budget = profile.daily_minutes
    if budget is not None and style["maintenance_min"] > budget + 10:
        reasons.append("maintenance_over_budget")
    if budget is not None and style["heat_required"] >= 2 and budget < 10:
        reasons.append("heat_over_budget")
    if style["length_band"] != "keep":
        idx = band_index(style["length_band"])
        if profile.min_length and idx < band_index(profile.min_length):
            reasons.append("too_short")
        if profile.max_length and idx > band_index(profile.max_length):
            reasons.append("too_long")
    avoided = _avoid_rules(style).intersection(profile.avoid)
    if avoided:
        reasons.append("avoided:" + ",".join(sorted(avoided)))
    return reasons


def evaluate(
    style: dict[str, Any],
    profile: Profile,
    weights: dict[str, float],
) -> StyleMatch:
    face_w = _avg_fit(style["face_fit"], weights)
    texture_w = style["texture_fit"].get(profile.texture or "", 0)
    density_w = style["density_fit"].get(profile.density or "", 0)
    breakdown: dict[str, float] = {}
    breakdown["face"] = round(W_FACE * face_w, 2)
    breakdown["texture"] = round(W_TEXTURE * texture_w, 2)
    breakdown["density"] = round(W_DENSITY * density_w, 2)

    hit_goals = [g for g in profile.goals if g in style["goals"]]
    breakdown["goals"] = round(min(GOAL_CAP, W_GOAL * len(hit_goals)), 2)
    hit_occasion = [o for o in profile.occasions if o in style["occasions"]]
    breakdown["occasion"] = round(W_OCCASION if hit_occasion else 0.0, 2)
    # 方案完整度：剪发解决整体轮廓；刘海/造型只解决局部，不能靠单项高分反超主方案。
    kind = style["kind"]
    breakdown["scope"] = round(
        W_SCOPE if kind == "cut" else (-4.0 if kind == "fringe" else -2.0), 2
    )

    budget = profile.daily_minutes or 0
    maintain = style["maintenance_min"]
    if maintain <= budget:
        breakdown["maintenance"] = round(W_MAINTENANCE_OK, 2)
    else:
        over = maintain - budget
        penalty = min(16.0, W_MAINTENANCE_OVER * over / max(budget, 5))
        breakdown["maintenance"] = round(-penalty, 2)
    breakdown["heat"] = round(
        -W_HEAT if style["heat_required"] >= 2 and budget < 10 else 0.0, 2
    )
    breakdown["risk"] = round(-min(RISK_CAP, W_RISK * len(style["risk"])), 2)

    raw = sum(breakdown.values())
    score = round(max(5.0, min(98.0, 50.0 + SCORE_SCALE * raw)), 1)

    reasons: list[str] = []
    top_shape = max(weights.items(), key=lambda kv: kv[1])[0]
    if face_w >= 1:
        reasons.append(
            f"对{FACE_ZH[top_shape]}友好：{FACE_REASON[top_shape]}；长度参照是「{style['cut']['length_ref']}」"
        )
    if texture_w >= 1 and profile.texture:
        reasons.append(f"{TEXTURE_ZH[profile.texture]}：{TEXTURE_REASON[profile.texture]}")
    if density_w >= 1 and profile.density:
        reasons.append(f"{DENSITY_ZH[profile.density]}：{DENSITY_REASON[profile.density]}")
    if hit_goals:
        reasons.append("命中你的目标：" + "、".join(hit_goals))
    if hit_occasion:
        reasons.append("适合场景：" + "、".join(hit_occasion))
    if maintain <= budget:
        reasons.append(f"每天约 {maintain} 分钟，在你的 {budget} 分钟预算内")

    risks = list(style["risk"])
    if budget and maintain > budget:
        risks.insert(0, f"每天约需 {maintain} 分钟，超出你的 {budget} 分钟预算")

    excluded = hard_reasons(style, profile, face_w)
    return StyleMatch(
        style=style,
        score=score,
        breakdown=breakdown,
        reasons=reasons[:4],
        risks=risks[:4],
        compromise=bool(excluded),
        compromise_reasons=excluded,
    )


def _diverse_pick(matches: list[StyleMatch], k: int) -> tuple[list[StyleMatch], str]:
    """主方案固定为最高分剪发；其余按分数补不同 family，最后统一排序（主方案置顶）。"""
    if not matches:
        return [], "没有可用方案"
    ordered = sorted(matches, key=lambda m: -m.score)
    main = next((m for m in ordered if m.style["kind"] == "cut"), ordered[0])
    picked: list[StyleMatch] = [main]
    used_family = {main.style["family"]}

    for m in ordered:
        if len(picked) >= k:
            break
        if m.style["family"] in used_family:
            continue
        picked.append(m)
        used_family.add(m.style["family"])

    note = ""
    if len(picked) < k:
        # 放宽 family，优先补刘海维度不同的方案
        used_bangs = {m.style["bangs"] != "none" for m in picked}
        rest = [m for m in ordered if m.id not in {p.id for p in picked}]
        rest.sort(key=lambda m: ((m.style["bangs"] != "none") in used_bangs, -m.score))
        for m in rest:
            if len(picked) >= k:
                break
            picked.append(m)
        note = "可用方案不足以做结构多样化，已按分数补足，可能出现同类结构"

    tail = sorted(picked[1:], key=lambda m: -m.score)
    return [picked[0], *tail][:k], note


def recommend(
    profile: Profile,
    *,
    k: int = 3,
    catalog: Iterable[dict[str, Any]] | None = None,
    report: FaceReport | None = None,
) -> ConsultResult:
    missing = profile.missing_for_recommend()
    if missing:
        raise ValueError("画像缺项: " + ", ".join(missing))

    pool = list(catalog) if catalog is not None else default_styles()
    if profile.measurements is not None:
        report = report or classify(profile.measurements)
        weights = face_weights(report)
    else:
        if not profile.face_shape:
            raise ValueError("缺少脸型判定")
        weights = {profile.face_shape: 1.0}

    evaluated = [evaluate(s, profile, weights) for s in pool]
    eligible = [m for m in evaluated if not m.compromise]
    excluded = [m for m in evaluated if m.compromise]
    eligible.sort(key=lambda m: -m.score)

    picked, diversity_note = _diverse_pick(eligible, k)
    if len(picked) < k and excluded:
        excluded.sort(key=lambda m: -m.score)
        need = k - len(picked)
        picked.extend(excluded[:need])
        diversity_note = (diversity_note + "；" if diversity_note else "") + (
            f"合格方案不足，补入 {min(need, len(excluded))} 个有明确冲突的备选，已标出原因"
        )

    reasons = Counter(r for m in excluded for r in m.compromise_reasons)
    note = ""
    if excluded:
        detail = "、".join(f"{k2}×{v}" for k2, v in reasons.most_common(3))
        note = f"按硬约束排除了 {len(excluded)} 个方案（{detail}）"
    return ConsultResult(
        profile=profile,
        face=report,
        matches=picked,
        note=note,
        diversity_note=diversity_note,
    )
