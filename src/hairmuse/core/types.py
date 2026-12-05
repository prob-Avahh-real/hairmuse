"""领域模型与枚举。所有失败都显式带 reason，禁止把失败伪装成成功。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# ---------- 枚举（字符串常量 + 中文标签；新增一类只需加表项） ----------

FACES = ("oval", "round", "square", "heart", "diamond", "oblong")
FACE_ZH = {
    "oval": "鹅蛋脸",
    "round": "圆脸",
    "square": "方脸",
    "heart": "心形脸",
    "diamond": "菱形脸",
    "oblong": "长脸",
}
FACE_TRAITS = {
    "oval": "比例均衡，几乎不挑轮廓，重点是放大优势而不是修正",
    "round": "脸长与脸宽接近、线条圆润，需要纵向线条和头顶高度",
    "square": "下颌角明显、下颌宽，需要柔化转角、避免下颌处的一刀切直线",
    "heart": "额头偏宽、下颌偏窄，需要在下颌附近补量、避免头顶过蓬",
    "diamond": "颧骨最宽、额头与下颌偏窄，需要打开额头与下颌两侧",
    "oblong": "脸长明显大于脸宽，需要横向宽度和刘海截断纵向线条",
}

TEXTURES = ("straight", "wavy", "curly")
TEXTURE_ZH = {"straight": "直发", "wavy": "微卷/自然波浪", "curly": "自然卷/沙发"}

DENSITIES = ("fine", "medium", "thick")
DENSITY_ZH = {"fine": "发量少/细软", "medium": "发量中等", "thick": "发量多/粗硬"}

BANDS = ("ear", "jaw", "shoulder", "collarbone", "chest")
BAND_ZH = {
    "ear": "耳际",
    "jaw": "下颌",
    "shoulder": "肩部",
    "collarbone": "锁骨",
    "chest": "胸前",
    "keep": "不改长度",
}
BAND_ORDER = {"ear": 0, "jaw": 1, "shoulder": 2, "collarbone": 3, "chest": 4}

GOALS = (
    "显脸小",
    "拉长脸型",
    "减龄",
    "好打理",
    "修饰额头",
    "增加蓬松",
    "显发量",
    "职场专业",
    "温柔氛围",
    "个性",
)
OCCASIONS = ("日常", "职场", "约会", "婚礼", "运动")
SCALPS = ("oily", "normal", "dry")
SCALP_ZH = {"oily": "偏油（一天就塌）", "normal": "中性", "dry": "偏干/敏感"}
CHEMICALS = ("perm", "dye", "bleach", "none")
CHEMICAL_ZH = {"perm": "烫过", "dye": "染过", "bleach": "漂过", "none": "没做过"}
AVOIDS = ("每天造型", "烫发", "染发", "漂发", "厚重刘海", "超短", "露额头", "贴头皮", "高维护")


# ---------- 错误 ----------


class HairMuseError(Exception):
    """工程统一错误基类。"""


class ProfileError(HairMuseError):
    def __init__(self, field_name: str, reason: str, hint: str = ""):
        self.field_name = field_name
        self.reason = reason
        self.hint = hint
        super().__init__(f"{field_name}: {reason}")


class LLMError(HairMuseError):
    def __init__(self, message: str, *, status: int | None = None, transient: bool = False):
        self.status = status
        self.transient = transient
        super().__init__(message)


class AgentError(HairMuseError):
    def __init__(self, reason: str, detail: str = ""):
        self.reason = reason
        self.detail = detail
        super().__init__(f"{reason}: {detail}" if detail else reason)


# ---------- 输入 ----------


@dataclass
class Ratios:
    r_len: float
    r_fore: float
    r_jaw: float
    angle: float | None


@dataclass
class Measurements:
    """四个厘米级测量 + 可选下颌角（度量角，deg）。比例才是判型依据，绝对值只做合理性校验。"""

    length: float
    width: float
    forehead: float
    jaw: float
    jaw_angle: float | None = None

    def ratios(self) -> Ratios:
        w = self.width or 1.0
        return Ratios(
            r_len=self.length / w,
            r_fore=self.forehead / w,
            r_jaw=self.jaw / w,
            angle=self.jaw_angle,
        )



@dataclass
class Profile:
    """一次咨询的用户画像。缺项由 missing_for_recommend() 显式列出。"""

    session_id: str = ""
    name: str = ""
    face_shape: str | None = None  # 自报或量测结论
    face_source: str = ""  # measured / self_report
    measurements: Measurements | None = None
    texture: str | None = None
    density: str | None = None
    hair_length: str | None = None
    min_length: str | None = None
    max_length: str | None = None
    daily_minutes: int | None = None
    scalp: str | None = None
    chemical: list[str] = field(default_factory=list)
    goals: list[str] = field(default_factory=list)
    occasions: list[str] = field(default_factory=list)
    avoid: list[str] = field(default_factory=list)
    notes: str = ""

    def missing_for_recommend(self) -> list[str]:
        missing: list[str] = []
        if not self.face_shape and not self.measurements:
            missing.append("face")
        if not self.texture:
            missing.append("texture")
        if not self.density:
            missing.append("density")
        if not self.hair_length:
            missing.append("hair_length")
        if self.daily_minutes is None:
            missing.append("daily_minutes")
        return missing

    def summary(self) -> dict[str, Any]:
        m = None
        if self.measurements:
            m = {
                "length": self.measurements.length,
                "width": self.measurements.width,
                "forehead": self.measurements.forehead,
                "jaw": self.measurements.jaw,
                "jaw_angle": self.measurements.jaw_angle,
            }
        return {
            "face_shape": self.face_shape,
            "face_source": self.face_source,
            "measurements": m,
            "texture": self.texture,
            "density": self.density,
            "hair_length": self.hair_length,
            "min_length": self.min_length,
            "max_length": self.max_length,
            "daily_minutes": self.daily_minutes,
            "scalp": self.scalp,
            "chemical": list(self.chemical),
            "goals": list(self.goals),
            "occasions": list(self.occasions),
            "avoid": list(self.avoid),
        }


# ---------- 输出 ----------


@dataclass
class FaceReport:
    shape: str
    probs: dict[str, float]
    margin: float
    mixed: bool
    second: str
    ratios: dict[str, float | None]
    notes: list[str] = field(default_factory=list)

    @property
    def confidence(self) -> float:
        return self.probs.get(self.shape, 0.0)


@dataclass
class StyleMatch:
    style: dict[str, Any]
    score: float
    breakdown: dict[str, float]
    reasons: list[str]
    risks: list[str]
    compromise: bool = False
    compromise_reasons: list[str] = field(default_factory=list)

    @property
    def id(self) -> str:
        return str(self.style.get("id", ""))

    @property
    def name(self) -> str:
        return str(self.style.get("name", ""))


@dataclass
class ConsultResult:
    profile: Profile
    face: FaceReport | None
    matches: list[StyleMatch]
    note: str = ""
    diversity_note: str = ""
    llm_copy: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "profile": self.profile.summary(),
            "face": None
            if self.face is None
            else {
                "shape": self.face.shape,
                "shape_zh": FACE_ZH.get(self.face.shape, self.face.shape),
                "confidence": round(self.face.confidence, 3),
                "mixed": self.face.mixed,
                "second": self.face.second,
                "second_zh": FACE_ZH.get(self.face.second, self.face.second),
                "ratios": self.face.ratios,
                "notes": self.face.notes,
            },
            "matches": [
                {
                    "id": m.id,
                    "name": m.name,
                    "en": m.style.get("en", ""),
                    "kind": m.style.get("kind", "cut"),
                    "family": m.style.get("family", ""),
                    "score": round(m.score, 1),
                    "breakdown": m.breakdown,
                    "reasons": m.reasons,
                    "risks": m.risks,
                    "compromise": m.compromise,
                    "compromise_reasons": m.compromise_reasons,
                    "length_band": m.style.get("length_band", "keep"),
                    "bangs": m.style.get("bangs", "none"),
                    "maintenance_min": m.style.get("maintenance_min", 0),
                }
                for m in self.matches
            ],
            "note": self.note,
            "diversity_note": self.diversity_note,
            "llm_copy": self.llm_copy,
        }
