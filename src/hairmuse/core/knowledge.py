"""风格知识库：加载、完整性校验、检索。数据与逻辑分离，新增发型只改 JSON。"""
from __future__ import annotations

import json
from functools import lru_cache
from importlib import resources
from typing import Any, Iterable

from .types import BAND_ORDER, HairMuseError

REQUIRED_STYLE_KEYS = {
    "id",
    "name",
    "en",
    "kind",
    "family",
    "length_band",
    "bangs",
    "layers",
    "volume",
    "face_fit",
    "texture_fit",
    "density_fit",
    "maintenance_min",
    "heat_required",
    "trim_days",
    "goals",
    "occasions",
    "risk",
    "tags",
    "cut",
    "color_hint",
    "care",
}
FACES = ("oval", "round", "square", "heart", "diamond", "oblong")
TEXTURES = ("straight", "wavy", "curly")
DENSITIES = ("fine", "medium", "thick")
BANDS = ("ear", "jaw", "shoulder", "collarbone", "chest", "keep")
KINDS = ("cut", "fringe", "styling")
BANGS = ("none", "curtain", "full", "side")
CUT_KEYS = ("outline", "length_ref", "layers_spec", "bangs_spec", "texture_spec", "avoid")


class KnowledgeError(HairMuseError):
    pass


def validate_style(style: dict[str, Any]) -> None:
    missing = REQUIRED_STYLE_KEYS - set(style)
    if missing:
        raise KnowledgeError(f"{style.get('id', '?')} 缺少字段: {sorted(missing)}")
    for group, keys in (("face_fit", FACES), ("texture_fit", TEXTURES), ("density_fit", DENSITIES)):
        table = style[group]
        if not isinstance(table, dict):
            raise KnowledgeError(f"{style['id']}.{group} 必须是对象")
        unknown = set(table) - set(keys)
        if unknown:
            raise KnowledgeError(f"{style['id']}.{group} 含未知键: {sorted(unknown)}")
        for key in keys:
            value = table.get(key, 0)
            if not isinstance(value, int) or not -2 <= value <= 2:
                raise KnowledgeError(f"{style['id']}.{group}.{key} 必须是 -2..2 的整数")
    if style["kind"] not in KINDS:
        raise KnowledgeError(f"{style['id']}.kind 非法: {style['kind']}")
    if style["length_band"] not in BANDS:
        raise KnowledgeError(f"{style['id']}.length_band 非法: {style['length_band']}")
    if style["bangs"] not in BANGS:
        raise KnowledgeError(f"{style['id']}.bangs 非法: {style['bangs']}")
    if not isinstance(style["maintenance_min"], int) or style["maintenance_min"] < 0:
        raise KnowledgeError(f"{style['id']}.maintenance_min 必须是非负整数")
    if style["heat_required"] not in (0, 1, 2):
        raise KnowledgeError(f"{style['id']}.heat_required 必须是 0/1/2")
    if not style["risk"]:
        raise KnowledgeError(f"{style['id']} 必须写出至少一条风险，禁止只报喜")
    cut = style["cut"]
    if not isinstance(cut, dict) or set(CUT_KEYS) - set(cut):
        raise KnowledgeError(f"{style['id']}.cut 缺字段: {sorted(set(CUT_KEYS) - set(cut or {}))}")
    for key in CUT_KEYS:
        if not str(cut.get(key, "")).strip():
            raise KnowledgeError(f"{style['id']}.cut.{key} 不能为空")


def validate_catalog(data: dict[str, Any]) -> None:
    styles = data.get("styles")
    if not isinstance(styles, list) or not styles:
        raise KnowledgeError("styles 必须是非空数组")
    seen: set[str] = set()
    for style in styles:
        validate_style(style)
        if style["id"] in seen:
            raise KnowledgeError(f"重复 id: {style['id']}")
        seen.add(style["id"])
    families = {s["family"] for s in styles}
    if len(families) < 4:
        raise KnowledgeError("family 太少，无法做结构多样化推荐")


@lru_cache(maxsize=1)
def load_catalog() -> dict[str, Any]:
    raw = resources.files("hairmuse").joinpath("data/styles.json").read_text(encoding="utf-8")
    data = json.loads(raw)
    validate_catalog(data)
    return data


def styles() -> list[dict[str, Any]]:
    return list(load_catalog()["styles"])


def get_style(style_id: str, catalog: Iterable[dict[str, Any]] | None = None) -> dict[str, Any]:
    pool = list(catalog) if catalog is not None else styles()
    for style in pool:
        if style["id"] == style_id:
            return style
    raise KnowledgeError(f"没有这个发型: {style_id}")


def band_index(band: str) -> int:
    if band not in BAND_ORDER:
        raise KnowledgeError(f"未知长度: {band}")
    return BAND_ORDER[band]


def within_length(style: dict[str, Any], min_length: str | None, max_length: str | None) -> bool:
    band = style.get("length_band", "keep")
    if band == "keep":
        return True
    idx = band_index(band)
    if min_length and idx < band_index(min_length):
        return False
    if max_length and idx > band_index(max_length):
        return False
    return True


def search(
    query: str = "",
    *,
    kind: str | None = None,
    family: str | None = None,
    limit: int = 8,
    catalog: Iterable[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """按关键词/类型检索，用于 agent 的候选探索；只返回摘要，不返回剪发全量文本。"""
    pool = list(catalog) if catalog is not None else styles()
    q = query.strip().lower()
    scored: list[tuple[int, dict[str, Any]]] = []
    for style in pool:
        if kind and style["kind"] != kind:
            continue
        if family and style["family"] != family:
            continue
        hay = " ".join(
            [style["name"], style["en"], *style["tags"], *style["goals"], *style["occasions"]]
        ).lower()
        if q and q not in hay:
            continue
        score = 0 if not q else hay.count(q)
        scored.append((score, style))
    scored.sort(key=lambda pair: (-pair[0], pair[1]["name"]))
    summaries = [
        {
            "id": s["id"],
            "name": s["name"],
            "kind": s["kind"],
            "length_band": s["length_band"],
            "bangs": s["bangs"],
            "maintenance_min": s["maintenance_min"],
            "tags": s["tags"],
        }
        for _, s in scored[:limit]
    ]
    return summaries
