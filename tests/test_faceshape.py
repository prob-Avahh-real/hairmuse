import pytest

from hairmuse.core.agent import DEMO_PAYLOAD, quick_consult
from hairmuse.core.faceshape import PROTOTYPES, classify, face_weights, validate
from hairmuse.core.types import Measurements, ProfileError


def profile_from_proto(shape: str, width: float = 14.0) -> Measurements:
    proto = PROTOTYPES[shape]
    return Measurements(
        length=proto["r_len"] * width,
        width=width,
        forehead=proto["r_fore"] * width,
        jaw=proto["r_jaw"] * width,
        jaw_angle=proto["angle"],
    )


@pytest.mark.parametrize("shape", list(PROTOTYPES))
def test_canonical_prototype_classifies_to_itself(shape):
    report = classify(profile_from_proto(shape))
    assert report.shape == shape
    assert report.confidence >= 0.6
    assert report.mixed is False


def test_probs_sum_to_one_and_weights_sum_to_one():
    report = classify(profile_from_proto("round"))
    assert sum(report.probs.values()) == pytest.approx(1.0)
    weights = face_weights(report)
    assert sum(weights.values()) == pytest.approx(1.0)


def test_between_oval_and_round_is_mixed():
    # 比例落在圆脸与鹅蛋脸之间的重合区：引擎必须承认不确定，而不是硬判一个
    m = Measurements(length=18.0, width=14.0, forehead=11.4, jaw=11.4)
    report = classify(m)
    assert {report.shape, report.second} == {"round", "oval"}
    assert report.mixed is True
    weights = face_weights(report)
    assert set(weights) == {"round", "oval"}
    assert sum(weights.values()) == pytest.approx(1.0)


def test_mixed_note_is_visible():
    report = classify(Measurements(length=18.0, width=14.0, forehead=11.4, jaw=11.4))
    assert report.mixed
    assert any("接近" in note for note in report.notes)


@pytest.mark.parametrize(
    "kwargs,field",
    [
        ({"length": 60.0}, "length"),
        ({"width": 2.0}, "width"),
        ({"forehead": 1.0}, "forehead"),
        ({"jaw": 40.0}, "jaw"),
        ({"length": 19.0, "width": 14.0, "forehead": 12.0, "jaw": 10.0, "jaw_angle": 10.0}, "jaw_angle"),
    ],
)
def test_measurements_out_of_range_raise_with_field(kwargs, field):
    base = {"length": 19.0, "width": 14.0, "forehead": 12.0, "jaw": 10.0}
    base.update(kwargs)
    with pytest.raises(ProfileError) as exc:
        validate(Measurements(**base))
    assert exc.value.field_name == field


def test_nan_is_rejected():
    with pytest.raises(ProfileError):
        validate(Measurements(length=float("nan"), width=14, forehead=12, jaw=10))


def test_demo_profile_end_to_end():
    result = quick_consult(DEMO_PAYLOAD)
    assert result.face is not None
    assert result.face.shape in PROTOTYPES
    assert len(result.matches) == 3
    assert all(m.score >= 5 for m in result.matches)
