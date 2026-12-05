"""画像解析与逐字段更新：所有外部输入（Web 表单 / agent 工具调用）都走这里校验。"""
from __future__ import annotations

from typing import Any

from .faceshape import classify, validate as validate_measurements
from .types import (
    AVOIDS,
    BANDS,
    CHEMICALS,
    DENSITIES,
    FACES,
    GOALS,
    OCCASIONS,
    SCALPS,
    TEXTURES,
    Measurements,
    Profile,
    ProfileError,
)


def _as_int(value: Any, field_name: str, lo: int, hi: int) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise ProfileError(field_name, "需要一个整数", f"范围 {lo}-{hi}")
    if not lo <= n <= hi:
        raise ProfileError(field_name, f"{n} 超出范围 {lo}-{hi}")
    return n


def _as_list(value: Any, field_name: str, allowed: tuple[str, ...]) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        raise ProfileError(field_name, "需要数组")
    out: list[str] = []
    for item in value:
        if item not in allowed:
            raise ProfileError(field_name, f"未知取值 {item!r}", f"可选: {', '.join(allowed)}")
        if item not in out:
            out.append(item)
    return out


def _one_of(value: Any, field_name: str, allowed: tuple[str, ...]) -> str:
    if value not in allowed:
        raise ProfileError(field_name, f"未知取值 {value!r}", f"可选: {', '.join(allowed)}")
    return str(value)


def parse_measurements(payload: Any) -> Measurements:
    if not isinstance(payload, dict):
        raise ProfileError("measurements", "需要 {length,width,forehead,jaw} 对象")
    fields: dict[str, float] = {}
    for key in ("length", "width", "forehead", "jaw"):
        if key not in payload:
            raise ProfileError(f"measurements.{key}", "缺少测量值")
        try:
            fields[key] = float(payload[key])
        except (TypeError, ValueError):
            raise ProfileError(f"measurements.{key}", "不是有效数字")
    angle = payload.get("jaw_angle")
    if angle in ("", None):
        angle = None
    else:
        try:
            angle = float(angle)
        except (TypeError, ValueError):
            raise ProfileError("measurements.jaw_angle", "不是有效数字")
    m = Measurements(jaw_angle=angle, **fields)
    validate_measurements(m)
    return m


FIELD_HINTS = {
    "face": "先测四个数据（脸长/脸宽/额宽/下颌宽），或用 face_shape 自报",
    "face_shape": f"可选: {', '.join(FACES)}",
    "texture": f"可选: {', '.join(TEXTURES)}",
    "density": f"可选: {', '.join(DENSITIES)}",
    "hair_length": "当前发长，可选: ear/jaw/shoulder/collarbone/chest",
    "daily_minutes": "每天愿意打理的分钟数，0-180",
    "scalp": f"可选: {', '.join(SCALPS)}",
}


def apply_patch(profile: Profile, patch: dict[str, Any]) -> list[str]:
    """把一批字段写进 profile；任一字段非法则整批拒绝（原子），返回已接受字段名。"""
    if not isinstance(patch, dict) or not patch:
        raise ProfileError("patch", "空更新")
    staged = Profile(**{**profile.__dict__, "measurements": profile.measurements})
    accepted: list[str] = []

    for field_name, value in patch.items():
        if field_name in ("length", "width", "forehead", "jaw", "jaw_angle"):
            merged = {
                key: getattr(staged.measurements, key)
                for key in ("length", "width", "forehead", "jaw", "jaw_angle")
            } if staged.measurements else {}
            merged[field_name] = value
            staged.measurements = parse_measurements(merged)
            staged.face_source = "measured"
            accepted.append(field_name)
            continue
        if field_name == "measurements":
            staged.measurements = parse_measurements(value)
            staged.face_source = "measured"
            accepted.append(field_name)
            continue
        if field_name == "face_shape":
            staged.face_shape = _one_of(value, "face_shape", FACES)
            staged.face_source = "self_report"
            accepted.append(field_name)
            continue
        if field_name == "face_source":
            # 允许 profile.summary() 的往返导入；它是派生字段，只接受两个合法值。
            staged.face_source = _one_of(value, "face_source", ("measured", "self_report"))
            accepted.append(field_name)
            continue
        if field_name == "face":
            # 兼容 agent 的语义化写法：{"mode": "self_report", "shape": "round"}
            if isinstance(value, dict) and value.get("mode") == "self_report":
                staged.face_shape = _one_of(value.get("shape"), "face_shape", FACES)
                staged.face_source = "self_report"
            elif isinstance(value, dict):
                staged.measurements = parse_measurements(value)
                staged.face_source = "measured"
            else:
                raise ProfileError("face", "需要 {shape} 或测量对象", FIELD_HINTS["face"])
            accepted.append(field_name)
            continue
        if field_name == "texture":
            staged.texture = _one_of(value, "texture", TEXTURES)
        elif field_name == "density":
            staged.density = _one_of(value, "density", DENSITIES)
        elif field_name == "hair_length":
            staged.hair_length = _one_of(value, "hair_length", BANDS[:5])
        elif field_name in ("min_length", "max_length"):
            setattr(staged, field_name, _one_of(value, field_name, BANDS[:5]))
        elif field_name == "daily_minutes":
            staged.daily_minutes = _as_int(value, field_name, 0, 180)
        elif field_name == "scalp":
            staged.scalp = _one_of(value, "scalp", SCALPS)
        elif field_name == "chemical":
            staged.chemical = _as_list(value, "chemical", CHEMICALS)
        elif field_name == "goals":
            staged.goals = _as_list(value, "goals", GOALS)
        elif field_name == "occasions":
            staged.occasions = _as_list(value, "occasions", OCCASIONS)
        elif field_name == "avoid":
            staged.avoid = _as_list(value, "avoid", AVOIDS)
        elif field_name == "notes":
            if not isinstance(value, str):
                raise ProfileError("notes", "需要字符串")
            staged.notes = value.strip()[:500]
        elif field_name == "name":
            if not isinstance(value, str):
                raise ProfileError("name", "需要字符串")
            staged.name = value.strip()[:40]
        else:
            raise ProfileError(field_name, "未知字段", f"可用: {', '.join(sorted(FIELD_HINTS))}")
        accepted.append(field_name)

    # 测量更新后立即判型；结果写回，但保留 face_source=measured。
    if staged.measurements is not None and staged.face_source == "measured":
        report = classify(staged.measurements)
        staged.face_shape = report.shape

    if staged.min_length and staged.max_length:
        from .knowledge import band_index

        if band_index(staged.min_length) > band_index(staged.max_length):
            raise ProfileError("min_length", "最短长度不能长于最长长度")

    for key, value in staged.__dict__.items():
        setattr(profile, key, value)
    return accepted


def build_profile(payload: dict[str, Any]) -> Profile:
    profile = Profile()
    if not isinstance(payload, dict):
        raise ProfileError("profile", "需要对象")
    apply_patch(profile, payload)
    return profile


def profile_from_form(payload: dict[str, Any]) -> Profile:
    """Web 表单入口：允许多选题为空数组；其余同 build_profile。"""
    clean = {k: v for k, v in payload.items() if v not in (None, "", [])}
    return build_profile(clean or {})
