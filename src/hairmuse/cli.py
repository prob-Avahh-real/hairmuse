"""CLI：交互自测、演示导出、知识库浏览、HTTP 服务。

定位：不依赖模型也能完整跑通（quick / demo / export），chat 才是 LLM 路径。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .core.agent import DEMO_PAYLOAD, ConsultAgent, quick_consult
from .core.card import render_card_html, render_markdown
from .core.faceshape import classify
from .core.knowledge import styles as all_styles
from .core.types import (
    AVOIDS,
    BAND_ZH,
    BANDS,
    FACE_ZH,
    ConsultResult,
    HairMuseError,
    LLMError,
    Measurements,
    Profile,
)

BAND_CHOICES = BANDS[:5]


def _ask(prompt: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    try:
        raw = input(f"{prompt}{suffix}: ").strip()
    except EOFError:
        raw = ""
    return raw or default


def _ask_number(prompt: str, default: float, lo: float, hi: float) -> float:
    while True:
        raw = _ask(prompt, f"{default:g}")
        try:
            value = float(raw)
        except ValueError:
            print("  需要数字，再试一次")
            continue
        if not lo <= value <= hi:
            print(f"  合理范围 {lo:g}-{hi:g}cm，再试一次")
            continue
        return value


def _ask_choice(prompt: str, options: list[tuple[str, str]], default_key: str) -> str:
    print(prompt)
    for idx, (key, label) in enumerate(options, 1):
        print(f"  {idx}) {label}")
    default_idx = [k for k, _ in options].index(default_key) + 1
    while True:
        raw = _ask("选择", str(default_idx))
        try:
            idx = int(raw)
        except ValueError:
            print("  输入序号")
            continue
        if 1 <= idx <= len(options):
            return options[idx - 1][0]
        print(f"  1-{len(options)}")


def _ask_multi(prompt: str, options: list[tuple[str, str]], default_keys: list[str]) -> list[str]:
    print(prompt + "（逗号分隔序号，可多选）")
    for idx, (key, label) in enumerate(options, 1):
        print(f"  {idx}) {label}")
    default_idx = ",".join(str([k for k, _ in options].index(k) + 1) for k in default_keys)
    while True:
        raw = _ask("选择", default_idx or "0")
        if raw in ("0", ""):
            return []
        parts = [p.strip() for p in raw.replace("，", ",").split(",") if p.strip()]
        picked: list[str] = []
        ok = True
        for part in parts:
            try:
                idx = int(part)
            except ValueError:
                ok = False
                break
            if not 1 <= idx <= len(options):
                ok = False
                break
            key = options[idx - 1][0]
            if key not in picked:
                picked.append(key)
        if ok:
            return picked
        print("  有非法序号，再试一次")


def _print_result(result: ConsultResult) -> None:
    print()
    if result.face:
        f = result.face
        mixed = f"，混合型（次选 {FACE_ZH[f.second]}）" if f.mixed else ""
        print(f"脸型：{FACE_ZH[f.shape]}（{f.confidence:.0%}{mixed}）")
    print(f"推荐 {len(result.matches)} 个方向：")
    for idx, match in enumerate(result.matches, 1):
        flag = " · 备选" if match.compromise else ""
        print(f"  {idx}. {match.name}  {match.score:.0f} 分{flag}")
    if result.note:
        print(f"  {result.note}")
    if result.diversity_note:
        print(f"  {result.diversity_note}")


def _save(result: ConsultResult, outdir: str, name: str = "hairmuse") -> tuple[str, str]:
    Path(outdir).mkdir(parents=True, exist_ok=True)
    html_path = os.path.join(outdir, f"{name}.html")
    md_path = os.path.join(outdir, f"{name}.md")
    Path(html_path).write_text(render_card_html(result, standalone=True), encoding="utf-8")
    Path(md_path).write_text(render_markdown(result), encoding="utf-8")
    return html_path, md_path


def cmd_quick(args: argparse.Namespace) -> int:
    print("HairMuse 自测（不调用模型）。回车用默认值。\n")
    print("测量指引：脸长=发际线中点到下巴尖；脸宽=两侧颧骨最宽；额宽=两侧额角；下颌宽=两侧下颌角。")
    measurements = Measurements(
        length=_ask_number("脸长 cm", 19.4, 10, 32),
        width=_ask_number("脸宽 cm", 14.2, 8, 24),
        forehead=_ask_number("额宽 cm", 13.1, 6, 22),
        jaw=_ask_number("下颌宽 cm", 11.4, 5, 20),
    )
    angle_raw = _ask("下颌角（可选，度；不确定直接回车）", "")
    if angle_raw:
        try:
            measurements.jaw_angle = float(angle_raw)
        except ValueError:
            print("  忽略非数字下颌角")
    report = classify(measurements)
    print(f"→ {FACE_ZH[report.shape]}（置信度 {report.confidence:.0%}）\n")

    texture = _ask_choice(
        "发质：",
        [("straight", "直发"), ("wavy", "微卷/自然波浪"), ("curly", "自然卷/沙发")],
        "straight",
    )
    density = _ask_choice(
        "发量：",
        [("fine", "少/细软"), ("medium", "中等"), ("thick", "多/粗硬")],
        "medium",
    )
    hair_length = _ask_choice(
        "当前长度：",
        [(b, BAND_ZH[b]) for b in BAND_CHOICES],
        "shoulder",
    )
    min_length = _ask_choice(
        "能接受剪到多短：",
        [(b, BAND_ZH[b]) for b in BAND_CHOICES],
        "jaw",
    )
    max_length = _ask_choice(
        "最多留到多长：",
        [(b, BAND_ZH[b]) for b in BAND_CHOICES],
        "collarbone",
    )
    minutes = int(_ask_number("每天愿意打理几分钟", 10, 0, 120))
    occasions = _ask_multi(
        "使用场景：",
        [("日常", "日常"), ("职场", "职场"), ("约会", "约会"), ("婚礼", "婚礼"), ("运动", "运动")],
        ["日常", "职场"],
    )
    goals = _ask_multi(
        "你最想解决的问题：",
        [(g, g) for g in ("显脸小", "拉长脸型", "减龄", "好打理", "修饰额头", "增加蓬松", "显发量", "职场专业", "温柔氛围", "个性")],
        ["显脸小", "好打理"],
    )
    avoid = _ask_multi(
        "明确不要：",
        [(a, a) for a in AVOIDS],
        [],
    )
    scalp = _ask_choice(
        "头皮：",
        [("oily", "偏油"), ("normal", "中性"), ("dry", "偏干/敏感")],
        "normal",
    )
    chemical = _ask_multi(
        "做过（可多选）：",
        [("perm", "烫"), ("dye", "染"), ("bleach", "漂"), ("none", "都没做过")],
        ["none"],
    )
    if "none" in chemical and len(chemical) > 1:
        chemical = [c for c in chemical if c != "none"]

    profile = Profile(
        measurements=measurements,
        face_shape=report.shape,
        face_source="measured",
        texture=texture,
        density=density,
        hair_length=hair_length,
        min_length=min_length,
        max_length=max_length,
        daily_minutes=minutes,
        scalp=scalp,
        chemical=[] if chemical == ["none"] else chemical,
        goals=goals,
        occasions=occasions,
        avoid=avoid,
    )
    result = quick_consult(profile.summary())
    _print_result(result)
    html_path, md_path = _save(result, args.out)
    print(f"\n完整卡片：{html_path}\nMarkdown：{md_path}")
    if args.verbose:
        print("\n" + render_markdown(result))
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    result = quick_consult(DEMO_PAYLOAD)
    html_path, md_path = _save(result, args.out, "hairmuse-demo")
    _print_result(result)
    print(f"\nHTML：{html_path}\nMarkdown：{md_path}")
    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    path = Path(args.profile)
    if not path.is_file():
        print(f"找不到文件：{path}", file=sys.stderr)
        return 2
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"JSON 解析失败：{exc}", file=sys.stderr)
        return 2
    try:
        result = quick_consult(payload)
    except HairMuseError as exc:
        print(f"画像不合法：{exc}", file=sys.stderr)
        return 2
    html_path, md_path = _save(result, args.out, "hairmuse-export")
    _print_result(result)
    print(f"\nHTML：{html_path}\nMarkdown：{md_path}")
    return 0


def cmd_styles(args: argparse.Namespace) -> int:
    pool = all_styles()
    print(f"{len(pool)} 个方案\n")
    for style in pool:
        print(
            f"- {style['id']:<22} {style['name']:<12} {style['kind']:<8} "
            f"{BAND_ZH.get(style['length_band'], style['length_band']):<6} "
            f"{style['maintenance_min']:>2} 分钟/天"
        )
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    from .server import run

    if args.host not in ("127.0.0.1", "localhost"):
        print(f"警告：绑定 {args.host} 会把服务暴露到局域网，请确认网络环境安全")
    run(args.host, args.port)
    return 0


def cmd_chat(args: argparse.Namespace) -> int:
    from .core.llm import LLM

    try:
        llm = LLM()
    except LLMError as exc:
        print(f"没有可用模型：{exc}\n提示：export DEEPSEEK_API_KEY=... 或写入 ~/.hermes/.env", file=sys.stderr)
        return 3
    agent = ConsultAgent(llm=llm)
    session = agent.new_session()
    print("缪斯：先说说你现在最不满意的地方，或者直接给我四个测量值。输入 /quit 退出，/save 导出。")
    while True:
        try:
            text = input("你：").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not text:
            continue
        if text in ("/quit", "/exit"):
            break
        if text == "/save":
            if session.result is None:
                print("缪斯：还没有方案可导出，再聊两句。")
                continue
            html_path, md_path = _save(session.result, args.out)
            print(f"已导出：{html_path} / {md_path}")
            continue
        try:
            turn = agent.chat(session, text)
        except LLMError as exc:
            print(f"[模型不可用] {exc}")
            continue
        except HairMuseError as exc:
            print(f"[出错] {exc}")
            continue
        print(f"缪斯：{turn['reply']}")
        if turn.get("result"):
            _print_result(session.result)  # type: ignore[arg-type]
    if session.result is not None:
        html_path, md_path = _save(session.result, args.out)
        print(f"已导出：{html_path} / {md_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hairmuse",
        description="HairMuse 发型缪斯 — 为女性发型设计而生的 AI 发型参谋",
    )
    parser.add_argument("--version", action="version", version=f"hairmuse {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    quick = sub.add_parser("quick", help="终端自测（不调用模型）")
    quick.add_argument("--out", default="out", help="导出目录，默认 out/")
    quick.add_argument("--verbose", action="store_true", help="打印完整 Markdown")
    quick.set_defaults(func=cmd_quick)

    demo = sub.add_parser("demo", help="用示例画像生成一份完整方案")
    demo.add_argument("--out", default="out")
    demo.add_argument("--json", action="store_true", help="额外打印结构化结果")
    demo.set_defaults(func=cmd_demo)

    export = sub.add_parser("export", help="从 JSON 画像导出方案")
    export.add_argument("profile", help="画像 JSON 路径")
    export.add_argument("--out", default="out")
    export.set_defaults(func=cmd_export)

    listing = sub.add_parser("styles", help="列出发型知识库")
    listing.set_defaults(func=cmd_styles)

    serve = sub.add_parser("serve", help="启动 HTTP 服务与手机页面")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
    serve.set_defaults(func=cmd_serve)

    chat = sub.add_parser("chat", help="与缪斯对话（需要 DeepSeek key）")
    chat.add_argument("--out", default="out")
    chat.set_defaults(func=cmd_chat)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        print("\n已取消")
        return 130
    except HairMuseError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
