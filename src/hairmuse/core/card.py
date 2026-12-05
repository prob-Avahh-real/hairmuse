"""咨询卡渲染：一份 HTML（可独立导出）+ 手表紧凑视图 + Markdown。

同一份渲染结果同时服务 Web、CLI 导出与分享，避免三处各画一套导致漂移。
"""
from __future__ import annotations

from html import escape
from typing import Any

from .brief import care_plan, markdown_brief, salon_brief
from .types import (
    BAND_ZH,
    DENSITY_ZH,
    FACE_TRAITS,
    FACE_ZH,
    SCALP_ZH,
    TEXTURE_ZH,
    ConsultResult,
    Profile,
    StyleMatch,
)

KIND_ZH = {"cut": "剪发", "fringe": "只改刘海", "styling": "造型方案"}


def _pips(level: int) -> str:
    level = max(1, min(5, level))
    return "".join(
        f'<span class="pip{" on" if i < level else ""}"></span>' for i in range(5)
    )


def _fit_pips(weight: int) -> int:
    return int(weight) + 3


def _budget_pips(profile: Profile, style: dict[str, Any]) -> int:
    if profile.daily_minutes is None:
        return 3
    diff = profile.daily_minutes - style["maintenance_min"]
    if diff >= 5:
        return 5
    if diff >= 0:
        return 4
    if diff >= -10:
        return 2
    return 1


def _profile_chips(profile: Profile) -> str:
    chips: list[str] = []
    if profile.texture:
        chips.append(TEXTURE_ZH[profile.texture])
    if profile.density:
        chips.append(DENSITY_ZH[profile.density])
    if profile.hair_length:
        chips.append("当前长度 " + BAND_ZH.get(profile.hair_length, profile.hair_length))
    if profile.scalp:
        chips.append(SCALP_ZH[profile.scalp].split("（")[0])
    if profile.daily_minutes is not None:
        chips.append(f"每天 {profile.daily_minutes} 分钟")
    for goal in profile.goals[:3]:
        chips.append(goal)
    return "".join(f'<span class="chip">{escape(c)}</span>' for c in chips)


def _face_panel(result: ConsultResult) -> str:
    report = result.face
    if report is None:
        shape = result.profile.face_shape or ""
        return f"""
        <div class="face-panel">
          <div class="face-main">
            <span class="face-label">自测脸型</span>
            <strong class="face-name">{escape(FACE_ZH.get(shape or "", shape or ""))}</strong>
          </div>
          <p class="face-trait">{escape(FACE_TRAITS.get(shape, ""))}</p>
          <p class="face-hint">自测结果没有置信度；如果拿不准，用四个测量值重新判定更可靠。</p>
        </div>"""

    ranked = sorted(report.probs.items(), key=lambda kv: kv[1], reverse=True)[:3]
    bars = "".join(
        f"""<div class="prob-row">
              <span class="prob-name">{escape(FACE_ZH[k])}</span>
              <span class="prob-track"><span class="prob-fill" style="width:{v * 100:.0f}%"></span></span>
              <span class="prob-num">{v * 100:.0f}%</span>
            </div>"""
        for k, v in ranked
    )
    mixed = (
        f'<p class="face-hint">与{FACE_ZH[report.second]}接近，方案已同时照顾两种轮廓。</p>'
        if report.mixed
        else ""
    )
    notes = "".join(f'<p class="face-hint">{escape(n)}</p>' for n in report.notes)
    return f"""
    <div class="face-panel">
      <div class="face-main">
        <span class="face-label">量测判定 · 置信度 {report.confidence:.0%}</span>
        <strong class="face-name">{escape(FACE_ZH[report.shape])}</strong>
        <span class="face-meta">脸长/宽 {float(report.ratios["r_len"] or 0):.2f} · 下颌/颧 {float(report.ratios["r_jaw"] or 0):.2f}</span>
      </div>
      <p class="face-trait">{escape(FACE_TRAITS[report.shape])}</p>
      <div class="probs">{bars}</div>
      {mixed}{notes}
    </div>"""


def _facts(style: dict[str, Any]) -> str:
    band = BAND_ZH.get(style["length_band"], style["length_band"])
    trim = f"{style['trim_days']} 天" if style["trim_days"] else "不涉及修剪"
    heat = {0: "免热工具", 1: "偶尔造型", 2: "每天热造型"}[style["heat_required"]]
    return f"""
    <div class="facts">
      <div class="fact"><span>落点</span><strong>{escape(band)}</strong></div>
      <div class="fact"><span>每天打理</span><strong>{style["maintenance_min"]} 分钟</strong></div>
      <div class="fact"><span>修剪周期</span><strong>{escape(trim)}</strong></div>
      <div class="fact"><span>热工具</span><strong>{heat}</strong></div>
    </div>"""


def _match_card(match: StyleMatch, profile: Profile, result: ConsultResult, rank: int) -> str:
    style = match.style
    brief = salon_brief(match, profile, result.face)
    care = care_plan(profile, match)
    why = "".join(f"<li>{escape(r)}</li>" for r in match.reasons)
    risks = "".join(f"<li>{escape(r)}</li>" for r in match.risks)
    items = "".join(
        f'<div class="brief-row"><span>{escape(i["label"])}</span><p>{escape(i["text"])}</p></div>'
        for i in brief["items"]
    )
    tailored = "".join(f"<li>{escape(t)}</li>" for t in brief["tailored"])
    avoid = "".join(f"<li>{escape(a)}</li>" for a in brief["avoid"])
    checklist = "".join(f"<li>{escape(c)}</li>" for c in brief["checklist"])
    care_items = "".join(f"<li>{escape(c)}</li>" for c in care)
    face_w = style["face_fit"].get(result.profile.face_shape or "", 0)
    meters = [
        ("脸型适配", _fit_pips(face_w)),
        ("发质适配", _fit_pips(style["texture_fit"].get(profile.texture or "", 0))),
        ("发量适配", _fit_pips(style["density_fit"].get(profile.density or "", 0))),
        ("预算匹配", _budget_pips(profile, style)),
    ]
    meter_html = "".join(
        f'<div class="meter"><span>{label}</span>{_pips(level)}</div>'
        for label, level in meters
    )
    compromise = ""
    if match.compromise:
        reasons = "、".join(match.compromise_reasons)
        compromise = f'<p class="compromise">备选：与你的条件有冲突（{escape(reasons)}），先解决冲突再考虑</p>'
    return f"""
    <article class="match{" compromise-card" if match.compromise else ""}">
      <header class="match-head">
        <span class="rank">{rank:02d}</span>
        <div class="match-title">
          <h3>{escape(match.name)}{'<span class="main-badge">主方案</span>' if rank == 1 else ''}</h3>
          <p>{escape(style.get("en", ""))} · {KIND_ZH.get(style["kind"], style["kind"])} · {escape(style["tags"][0])}</p>
        </div>
        <div class="score" style="--pct:{match.score:.0f}"><span>{match.score:.0f}</span><small>分</small></div>
      </header>
      {compromise}
      {_facts(style)}
      <div class="meters">{meter_html}</div>
      <div class="block">
        <h4>为什么适合你</h4>
        <ul class="why">{why}</ul>
      </div>
      <div class="block risk">
        <h4>先说风险</h4>
        <ul>{risks}</ul>
      </div>
      <details class="brief">
        <summary>沙龙沟通卡 · 直接把这段给发型师看</summary>
        <div class="brief-body">
          <p class="brief-lead">{escape(brief["headline"])}</p>
          {items}
          <h4>我的情况（请按这个判断）</h4>
          <ul>{tailored}</ul>
          <h4>明确不要</h4>
          <ul class="avoid">{avoid}</ul>
          <h4>下剪前确认</h4>
          <ul class="checklist">{checklist}</ul>
        </div>
      </details>
      <details class="brief">
        <summary>回家怎么打理</summary>
        <div class="brief-body"><ul>{care_items}</ul></div>
      </details>
    </article>"""


def render_card_html(result: ConsultResult, *, standalone: bool = False) -> str:
    profile = result.profile
    cards = "".join(
        _match_card(m, profile, result, i) for i, m in enumerate(result.matches, 1)
    )
    notes = ""
    if result.diversity_note:
        notes += f'<p class="section-note">{escape(result.diversity_note)}</p>'
    if result.note:
        notes += f'<p class="section-note">{escape(result.note)}</p>'
    llm = f'<p class="copy">{escape(result.llm_copy)}</p>' if result.llm_copy else ""
    body = f"""
    <div class="hm-wrap">
      <header class="hero">
        <p class="eyebrow">HAIRMUSE · 发型参谋</p>
        <h1>你的发型方案</h1>
        <p class="lede">不是三个同款，是三个方向：一个最稳、一个换气质、一个低风险试水。每个都附「给发型师的话」。</p>
        {_face_panel(result)}
        <div class="chips">{_profile_chips(profile)}</div>
      </header>
      {llm}
      <section class="matches">
        <div class="section-head"><h2>推荐方向</h2><span>主方案 + 两个不同方向</span></div>
        {cards}
        {notes}
      </section>
      <footer class="foot">
        <p>判断依据：你的自述与四个测量比例 + 结构化发型适配规则；分数可复现，不是随机文案。</p>
        <p>边界：本工具不做医疗判断。发际线明显后移、成片脱发、头皮红肿瘙痒，请先看皮肤科。</p>
        <p>隐私：默认不收集照片；咨询数据只存在本机。</p>
      </footer>
    </div>"""
    if standalone:
        return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{escape(result.matches[0].name if result.matches else "发型方案")} · HairMuse</title>
<style>{CARD_CSS}</style></head>
<body class="standalone">{body}</body></html>"""
    return body


def render_watch_html(result: ConsultResult) -> str:
    if not result.matches:
        return '<div class="watch"><p>还没有可用方案</p></div>'
    top = result.matches[0]
    shape = FACE_ZH.get(result.profile.face_shape or "", "未判定")
    return f"""
    <div class="watch">
      <p class="watch-brand">HAIRMUSE</p>
      <p class="watch-shape">{escape(shape)}</p>
      <p class="watch-name">{escape(top.name)}</p>
      <p class="watch-score">{top.score:.0f}<span>分</span></p>
      <p class="watch-tags">{escape(" · ".join(top.style["tags"][:2]))}</p>
      <p class="watch-hint">打开手机看完整沙龙卡</p>
    </div>"""


def render_markdown(result: ConsultResult) -> str:
    lines = ["# HairMuse 发型方案", ""]
    if result.face:
        f = result.face
        lines += [
            f"**脸型判定**：{FACE_ZH[f.shape]}（置信度 {f.confidence:.0%}"
            + (f"，混合型，次选 {FACE_ZH[f.second]}" if f.mixed else "")
            + "）",
            "",
            f"> {FACE_TRAITS[f.shape]}",
            "",
        ]
    chips = [c for c in [
        TEXTURE_ZH.get(result.profile.texture or "", ""),
        DENSITY_ZH.get(result.profile.density or "", ""),
        f"每天 {result.profile.daily_minutes} 分钟" if result.profile.daily_minutes is not None else "",
    ] if c]
    if chips:
        lines += ["画像：" + " · ".join(chips), ""]
    for i, m in enumerate(result.matches, 1):
        brief = salon_brief(m, result.profile, result.face)
        care = care_plan(result.profile, m)
        lines += [f"## {i:02d} {m.name}（{m.score:.0f} 分）", ""]
        lines += [f"- 每天打理：{m.style['maintenance_min']} 分钟"]
        lines += [f"- 落点：{BAND_ZH.get(m.style['length_band'], m.style['length_band'])}"]
        lines += ["", "**为什么适合你**", ""] + [f"- {r}" for r in m.reasons]
        lines += ["", "**风险**", ""] + [f"- {r}" for r in m.risks]
        lines += ["", markdown_brief(brief, care), ""]
    if result.note:
        lines += [f"> {result.note}", ""]
    lines += ["> 边界：不做医疗判断；持续脱发或头皮炎症请先就医。", ""]
    return "\n".join(lines)


CARD_CSS = """
:root{
  --bg:#f7f2ea; --card:#fffdf9; --ink:#241f1b; --muted:#6f665e;
  --line:#e6dbcd; --accent:#a8492f; --accent-soft:#f3ded5; --sage:#5f7059;
  --radius:18px;
}
@media (prefers-color-scheme: dark){
  :root{ --bg:#171412; --card:#211c19; --ink:#f3ece3; --muted:#b0a396;
    --line:#3a302a; --accent:#e08363; --accent-soft:#3d2a22; --sage:#9db08f; }
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
  font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Noto Sans SC",sans-serif;
  line-height:1.75;-webkit-font-smoothing:antialiased}
.hm-wrap{max-width:760px;margin:0 auto;padding:28px 22px 64px}
.eyebrow{font-size:11px;letter-spacing:.22em;color:var(--accent);margin:0 0 10px}
h1,h2,h3,h4,.face-name,.score span{font-family:"Songti SC","Noto Serif SC",Georgia,serif;font-weight:600}
h1{font-size:30px;line-height:1.25;margin:0 0 12px}
.lede{margin:0 0 24px;color:var(--muted);font-size:15px}
.face-panel{background:var(--card);border:1px solid var(--line);border-radius:var(--radius);
  padding:22px;margin-bottom:18px}
.face-main{display:flex;flex-wrap:wrap;align-items:baseline;gap:10px 14px}
.face-label{font-size:12px;letter-spacing:.08em;color:var(--muted)}
.face-name{font-size:28px;color:var(--accent)}
.face-meta{font-size:12px;color:var(--muted)}
.face-trait{margin:10px 0 14px;font-size:14.5px}
.face-hint{margin:8px 0 0;font-size:12.5px;color:var(--muted)}
.probs{display:grid;gap:6px;margin-top:4px}
.prob-row{display:grid;grid-template-columns:56px 1fr 42px;align-items:center;gap:10px;font-size:12px;color:var(--muted)}
.prob-track{height:6px;background:var(--line);border-radius:99px;overflow:hidden}
.prob-fill{display:block;height:100%;background:var(--accent);border-radius:99px}
.prob-num{text-align:right;font-variant-numeric:tabular-nums}
.chips{display:flex;flex-wrap:wrap;gap:8px}
.chip{font-size:12px;padding:5px 11px;border-radius:99px;background:var(--accent-soft);color:var(--accent)}
.section-head{display:flex;align-items:baseline;justify-content:space-between;margin:38px 0 6px}
.section-head h2{font-size:22px;margin:0}
.section-head span{font-size:12px;color:var(--muted)}
.section-note{font-size:12.5px;color:var(--muted);margin:8px 0 0}
.match{border-top:1px solid var(--line);padding:30px 0 8px}
.match-head{display:grid;grid-template-columns:44px 1fr auto;gap:14px;align-items:start}
.rank{font-family:"Songti SC",Georgia,serif;font-size:30px;color:var(--accent);opacity:.55;line-height:1}
.match-title h3{margin:0;font-size:23px}
.main-badge{
  font-family:-apple-system,"PingFang SC",sans-serif;font-size:10px;font-weight:600;
  color:var(--accent);border:1px solid var(--accent);border-radius:6px;padding:1px 6px;
  margin-left:8px;vertical-align:3px;letter-spacing:.06em;white-space:nowrap;
}
.match-title p{margin:4px 0 0;font-size:12px;color:var(--muted);letter-spacing:.02em}
.score{width:58px;height:58px;border-radius:50%;display:grid;place-items:center;align-content:center;
  background:conic-gradient(var(--accent) calc(var(--pct)*1%), var(--line) 0);
  position:relative}
.score::after{content:"";position:absolute;inset:4px;background:var(--bg);border-radius:50%}
.score span,.score small{position:relative;z-index:1;line-height:1}
.score span{font-size:19px}
.score small{font-size:10px;color:var(--muted);margin-top:2px}
.facts{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:20px 0 14px}
.fact{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 12px}
.fact span{display:block;font-size:11px;color:var(--muted);margin-bottom:2px}
.fact strong{font-size:13.5px;font-weight:600}
.meters{display:grid;grid-template-columns:repeat(2,1fr);gap:8px 18px;margin:14px 0 5px}
.meter{display:flex;align-items:center;justify-content:space-between;font-size:12px;color:var(--muted)}
.pip{width:9px;height:9px;border-radius:50%;background:var(--line);display:inline-block;margin-left:4px}
.pip.on{background:var(--accent)}
.meter .pip:first-of-type{margin-left:0}
.block{margin-top:22px}
.block h4{font-size:13px;letter-spacing:.04em;margin:0 0 8px}
ul{margin:0;padding-left:18px}
li{margin:5px 0;font-size:14.5px}
.why li::marker{color:var(--accent)}
.risk{background:var(--accent-soft);border-radius:14px;padding:14px 18px}
.risk h4{color:var(--accent)}
.risk li{font-size:13.5px}
.compromise{background:var(--accent-soft);color:var(--accent);border-radius:10px;
  padding:8px 12px;font-size:12.5px;margin:14px 0 0}
.brief{margin-top:18px;border:1px solid var(--line);border-radius:14px;background:var(--card)}
.brief summary{cursor:pointer;padding:14px 18px;font-size:14px;font-weight:600;list-style:none}
.brief summary::-webkit-details-marker{display:none}
.brief summary::after{content:"＋";float:right;color:var(--accent)}
.brief[open] summary::after{content:"－"}
.brief-body{padding:0 18px 18px}
.brief-lead{font-family:"Songti SC",Georgia,serif;font-size:17px;margin:2px 0 14px}
.brief-row{display:grid;grid-template-columns:74px 1fr;gap:10px;padding:8px 0;border-top:1px dashed var(--line)}
.brief-row span{font-size:12px;color:var(--muted)}
.brief-row p{margin:0;font-size:14px}
.brief-body h4{margin:18px 0 6px;font-size:13px}
.avoid li::marker{color:var(--accent)}
.checklist{list-style:none;padding-left:0}
.checklist li::before{content:"□ ";color:var(--accent)}
.copy{margin:14px 0 0;padding:14px 16px;border-left:3px solid var(--accent);
  background:var(--card);border-radius:0 12px 12px 0;font-size:14px}
.foot{margin-top:44px;border-top:1px solid var(--line);padding-top:18px}
.foot p{margin:6px 0;font-size:12px;color:var(--muted);line-height:1.7}
.watch{width:100%;padding:18px 14px;color:var(--ink);background:var(--bg);
  font-family:-apple-system,"PingFang SC",sans-serif;text-align:center}
.watch-brand{font-size:9px;letter-spacing:.22em;color:var(--accent);margin:0}
.watch-shape{font-size:12px;color:var(--muted);margin:6px 0 0}
.watch-name{font-family:"Songti SC",serif;font-size:20px;margin:2px 0 0;line-height:1.3}
.watch-score{font-size:26px;margin:4px 0 0;color:var(--accent)}
.watch-score span{font-size:10px;margin-left:2px}
.watch-tags{font-size:11px;color:var(--muted);margin:4px 0 0}
.watch-hint{font-size:10px;color:var(--muted);margin:10px 0 0;opacity:.8}
@media (max-width:520px){
  .hm-wrap{padding:22px 16px 56px}
  h1{font-size:26px}
  .facts{grid-template-columns:repeat(2,1fr)}
  .meters{grid-template-columns:1fr}
  .match-head{grid-template-columns:34px 1fr auto;gap:10px}
  .score{width:50px;height:50px}
  .brief summary{font-size:13px}
}
@media (max-width:300px), (max-height:320px){
  .hm-wrap{padding:10px 10px 30px}
  h1{font-size:19px}
  .lede,.face-trait,.face-hint{font-size:11px}
  .face-name{font-size:20px}
  .facts{grid-template-columns:1fr}
  .match-title h3{font-size:17px}
  .rank{font-size:20px}
  .score{width:42px;height:42px}
  .score span{font-size:15px}
}
"""
