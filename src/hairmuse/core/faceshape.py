"""脸型量化：四个测量比例 → 六个脸型原型的相似度分布。

为什么不是「让用户自己选脸型」：自报脸型在圆/方、心形/菱形之间误判率很高，
而错判会直接推到错的轮廓。这里用可复现的比例打分，并输出置信度与混合型
（top1 与 top2 差距很小时不假装确定）。

诚实边界：原型与容差来自造型师常用比例（结构性判断），不是临床人脸测量学
标准；判定只用于发型建议，不做任何医学/身份判断。
"""
from __future__ import annotations

import math

from .types import FACE_ZH, Measurements, ProfileError, FaceReport

# 每个原型的典型比例（脸长/脸宽、额宽/脸宽、下颌宽/脸宽、下颌角）
PROTOTYPES: dict[str, dict[str, float]] = {
    "oval": {"r_len": 1.42, "r_fore": 0.88, "r_jaw": 0.78, "angle": 120.0},
    "round": {"r_len": 1.24, "r_fore": 0.90, "r_jaw": 0.88, "angle": 118.0},
    "square": {"r_len": 1.34, "r_fore": 0.93, "r_jaw": 0.93, "angle": 128.0},
    "oblong": {"r_len": 1.72, "r_fore": 0.88, "r_jaw": 0.80, "angle": 119.0},
    "heart": {"r_len": 1.44, "r_fore": 0.97, "r_jaw": 0.70, "angle": 112.0},
    "diamond": {"r_len": 1.55, "r_fore": 0.79, "r_jaw": 0.75, "angle": 116.0},
}

SIGMA = {"r_len": 0.12, "r_fore": 0.07, "r_jaw": 0.08, "angle": 7.0}
MIXED_MARGIN = 0.07
LOW_CONFIDENCE = 0.32


def _gauss(x: float, mu: float, sigma: float) -> float:
    return math.exp(-0.5 * ((x - mu) / sigma) ** 2)


def validate(measurements: Measurements) -> None:
    m = measurements
    for name, value, lo, hi in (
        ("length", m.length, 10.0, 32.0),
        ("width", m.width, 8.0, 24.0),
        ("forehead", m.forehead, 6.0, 22.0),
        ("jaw", m.jaw, 5.0, 20.0),
    ):
        if value is None or not math.isfinite(float(value)):
            raise ProfileError(name, "测量值不是有效数字", "填厘米数，例如 19.5")
        if not (lo <= float(value) <= hi):
            raise ProfileError(name, f"测量值 {value}cm 超出合理范围 {lo}-{hi}cm", "确认单位是厘米")
    if m.jaw_angle is not None and not (80.0 <= m.jaw_angle <= 170.0):
        raise ProfileError("jaw_angle", "下颌角应在 80-170 度之间", "不确定就留空")


def classify(measurements: Measurements) -> FaceReport:
    """返回排序后的概率分布；top1 与 top2 接近时标记 mixed，供引擎混合加权。"""
    validate(measurements)
    r = measurements.ratios()
    raw: dict[str, float] = {}
    for shape, proto in PROTOTYPES.items():
        s = (
            _gauss(r.r_len, proto["r_len"], SIGMA["r_len"])
            * _gauss(r.r_fore, proto["r_fore"], SIGMA["r_fore"])
            * _gauss(r.r_jaw, proto["r_jaw"], SIGMA["r_jaw"])
        )
        if r.angle is not None:
            s *= _gauss(r.angle, proto["angle"], SIGMA["angle"])
        raw[shape] = max(s, 1e-9)
    total = sum(raw.values())
    probs = {k: v / total for k, v in raw.items()}
    ranked = sorted(probs.items(), key=lambda kv: kv[1], reverse=True)
    top, second = ranked[0], ranked[1]
    mixed = (top[1] - second[1]) < MIXED_MARGIN or top[1] < LOW_CONFIDENCE
    notes: list[str] = []
    r_len = r.r_len
    if r_len > 2.0 or r_len < 1.05:
        notes.append("脸长/脸宽比例偏离常见区间，可能是测量位置偏差（发际线或下巴点），建议复测")
    if mixed:
        notes.append(
            f"{FACE_ZH[top[0]]}与{FACE_ZH[second[0]]}接近，推荐会同时照顾两种轮廓"
        )
    return FaceReport(
        shape=top[0],
        probs=probs,
        margin=top[1] - second[1],
        mixed=mixed,
        second=second[0],
        ratios={"r_len": r.r_len, "r_fore": r.r_fore, "r_jaw": r.r_jaw, "angle": r.angle},
        notes=notes,
    )


def face_weights(report: FaceReport) -> dict[str, float]:
    """把判定转成用于打分的脸型权重：确定型取 top1；混合型按概率加权 top2。"""
    if not report.mixed:
        return {report.shape: 1.0}
    a, b = report.shape, report.second
    total = max(report.probs[a] + report.probs[b], 1e-9)
    return {a: report.probs[a] / total, b: report.probs[b] / total}


def shape_label(shape: str | None) -> str:
    return FACE_ZH.get(shape or "", shape or "未判定")
