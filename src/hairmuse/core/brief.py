"""沙龙沟通卡与护理方案：把引擎结论翻成「能直接给发型师看」的话。

这是产品最容易被低估的部分：多数剪坏不是因为选错风格，而是因为说不清长度、
层次起点和禁忌。所有句子都由结构化字段生成，不靠模型自由发挥。
"""
from __future__ import annotations

from typing import Any

from .types import (
    BAND_ZH,
    CHEMICAL_ZH,
    DENSITY_ZH,
    FACE_ZH,
    SCALP_ZH,
    TEXTURE_ZH,
    FaceReport,
    Profile,
    StyleMatch,
)

CUT_LABELS = (
    ("outline", "整体轮廓"),
    ("length_ref", "长度参照"),
    ("layers_spec", "层次位置"),
    ("bangs_spec", "刘海规格"),
    ("texture_spec", "打薄/纹理"),
)


def _tailored(match: StyleMatch, profile: Profile, report: FaceReport | None) -> list[str]:
    lines: list[str] = []
    if report is not None:
        r = report.ratios
        conf = f"{report.confidence:.0%}"
        mixed = f"，混合型（次选 {FACE_ZH[report.second]}）" if report.mixed else ""
        r_len = float(r["r_len"] or 0.0)
        r_fore = float(r["r_fore"] or 0.0)
        r_jaw = float(r["r_jaw"] or 0.0)
        lines.append(
            f"我的脸型：{FACE_ZH[report.shape]}（量测置信度 {conf}{mixed}）；"
            f"脸长/脸宽 {r_len:.2f}，额宽/颧宽 {r_fore:.2f}，"
            f"下颌/颧宽 {r_jaw:.2f}"
        )
    elif profile.face_shape:
        lines.append(f"我的脸型：{FACE_ZH[profile.face_shape]}（自测）")
    if profile.texture and profile.density:
        lines.append(f"发质发量：{TEXTURE_ZH[profile.texture]}、{DENSITY_ZH[profile.density]}")
    if profile.scalp:
        lines.append(f"头皮：{SCALP_ZH[profile.scalp]}")
    if profile.chemical:
        lines.append("做过：" + "、".join(CHEMICAL_ZH[c] for c in profile.chemical))
    if profile.daily_minutes is not None:
        budget = profile.daily_minutes
        need = match.style["maintenance_min"]
        if need > budget:
            lines.append(f"我每天最多打理 {budget} 分钟，这个方案约需 {need} 分钟，请在层次上减负")
        else:
            lines.append(f"我每天最多打理 {budget} 分钟，请保证我自己能吹出这个形状")
    if profile.avoid:
        lines.append("明确不要：" + "、".join(profile.avoid))
    return lines


def salon_brief(
    match: StyleMatch,
    profile: Profile,
    report: FaceReport | None = None,
) -> dict[str, Any]:
    style = match.style
    items = [
        {"label": label, "text": style["cut"][key]} for key, label in CUT_LABELS
    ]
    items.append({"label": "发色建议", "text": style["color_hint"]})
    tailored = _tailored(match, profile, report)
    checklist = [
        "先干发确认发尾落点与层次起点，再湿剪",
        f"确认长度参照：{style['cut']['length_ref']}",
        "确认打薄比例与禁区（刘海区/发尾是否保留厚度）",
        "剪完让我自己吹一次，确认能在预算时间内复现",
    ]
    if style["kind"] == "fringe":
        checklist = [
            "只动前额发片，后区与长度不要碰",
            f"确认刘海落点：{style['cut']['length_ref']}",
            "确认发片厚度与分线位置",
            "剪完教我怎么吹出外翻",
        ]
    elif style["kind"] == "styling":
        checklist = [
            "这是造型方案，不是剪发方案，先确认不动长度",
            "确认需要用到的工具（卷棒/抓夹/发油）",
            "让发型师示范一次，我录像",
        ]
    return {
        "style_id": match.id,
        "style_name": match.name,
        "en": style.get("en", ""),
        "score": match.score,
        "headline": f"{match.name} · 沙龙沟通卡",
        "items": items,
        "avoid": [style["cut"]["avoid"], *style["risk"]],
        "tailored": tailored,
        "checklist": checklist,
        "length_band": BAND_ZH.get(style["length_band"], style["length_band"]),
    }


def care_plan(profile: Profile, match: StyleMatch) -> list[str]:
    style = match.style
    plan = list(style["care"])
    if profile.scalp == "oily":
        plan.append("偏油头皮：1-2 天洗一次，重点清洁发根；刘海区可只洗局部")
    elif profile.scalp == "dry":
        plan.append("偏干/敏感头皮：2-3 天洗一次，水温不超过 38°C，护发素避开发根")
    else:
        plan.append("中性头皮：按出油情况 2-3 天洗一次即可")
    if style["trim_days"]:
        plan.append(f"每 {style['trim_days']} 天修一次形状，超过这个周期轮廓会走样")
    if "bleach" in profile.chemical:
        plan.append("漂过的头发避免每天高温夹板，造型前一定用隔热喷雾")
    if "perm" in profile.chemical:
        plan.append("烫后 48 小时内不洗头、不扎紧，卷度定型后才算稳定")
    return plan


def markdown_brief(brief: dict[str, Any], care: list[str]) -> str:
    lines = [f"## {brief['headline']}", "", "### 给发型师"]
    for item in brief["items"]:
        lines.append(f"- **{item['label']}**：{item['text']}")
    lines += ["", "### 我的情况"]
    lines += [f"- {line}" for line in brief["tailored"]]
    lines += ["", "### 明确不要"]
    lines += [f"- {line}" for line in brief["avoid"]]
    lines += ["", "### 剪前确认"]
    lines += [f"- [ ] {line}" for line in brief["checklist"]]
    lines += ["", "### 回家怎么打理"]
    lines += [f"- {line}" for line in care]
    return "\n".join(lines)
