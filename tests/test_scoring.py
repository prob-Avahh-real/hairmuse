import pytest

from hairmuse.core.agent import DEMO_PAYLOAD, quick_consult
from hairmuse.core.knowledge import get_style
from hairmuse.core.profile import build_profile
from hairmuse.core.scoring import evaluate, recommend
from hairmuse.core.types import ProfileError


def demo_profile():
    return build_profile(DEMO_PAYLOAD)


def test_recommendation_is_deterministic():
    a = quick_consult(DEMO_PAYLOAD)
    b = quick_consult(DEMO_PAYLOAD)
    assert [m.id for m in a.matches] == [m.id for m in b.matches]
    assert [m.score for m in a.matches] == [m.score for m in b.matches]
    assert a.note == b.note


def test_top3_is_sorted_and_structurally_diverse():
    result = quick_consult(DEMO_PAYLOAD)
    assert result.matches[0].style["kind"] == "cut"
    tail = [m.score for m in result.matches[1:]]
    assert tail == sorted(tail, reverse=True)
    families = [m.style["family"] for m in result.matches]
    assert len(set(families)) == len(families), families


def test_scores_are_not_saturated():
    result = quick_consult(DEMO_PAYLOAD)
    assert len({m.score for m in result.matches}) > 1
    assert all(5 <= m.score <= 98 for m in result.matches)


def test_every_match_has_reasons_and_risks():
    result = quick_consult(DEMO_PAYLOAD)
    for match in result.matches:
        assert match.reasons
        assert match.risks


def test_hard_length_constraint_excludes_short_styles():
    profile = build_profile(
        {
            "face_shape": "oval",
            "texture": "straight",
            "density": "medium",
            "hair_length": "chest",
            "min_length": "chest",
            "daily_minutes": 20,
        }
    )
    style = get_style("french-bob")
    match = evaluate(style, profile, {"oval": 1.0})
    assert "too_short" in match.compromise_reasons


def test_face_mismatch_is_hard_excluded():
    profile = build_profile(
        {
            "face_shape": "round",
            "texture": "straight",
            "density": "medium",
            "hair_length": "chest",
            "daily_minutes": 30,
        }
    )
    match = evaluate(get_style("blunt-fringe"), profile, {"round": 1.0})
    assert "face_mismatch" in match.compromise_reasons


def test_maintenance_budget_is_enforced():
    profile = build_profile(
        {
            "face_shape": "oval",
            "texture": "straight",
            "density": "medium",
            "hair_length": "chest",
            "daily_minutes": 0,
        }
    )
    match = evaluate(get_style("soft-waves"), profile, {"oval": 1.0})
    assert "maintenance_over_budget" in match.compromise_reasons


def test_avoid_tags_translate_to_constraints():
    profile = build_profile(
        {
            "face_shape": "oval",
            "texture": "straight",
            "density": "medium",
            "hair_length": "chest",
            "daily_minutes": 30,
            "avoid": ["厚重刘海", "每天造型"],
        }
    )
    blunt = evaluate(get_style("blunt-fringe"), profile, {"oval": 1.0})
    waves = evaluate(get_style("soft-waves"), profile, {"oval": 1.0})
    assert any(reason.startswith("avoided") for reason in blunt.compromise_reasons)
    assert any(reason.startswith("avoided") for reason in waves.compromise_reasons)


def test_hard_constraints_are_never_silently_ignored():
    profile = build_profile(
        {
            "face_shape": "oblong",
            "texture": "curly",
            "density": "thick",
            "hair_length": "chest",
            "daily_minutes": 0,
            "avoid": ["超短", "厚重刘海", "每天造型", "烫发", "高维护", "露额头", "贴头皮", "染发"],
        }
    )
    result = recommend(profile)
    # 仍能给出方案（造型/刘海类），但每个方案都必须真的满足硬约束
    assert result.matches
    assert all(not m.compromise for m in result.matches)
    assert result.note  # 明确告知排除了多少、为什么


def test_compromise_fill_is_marked_when_catalog_is_too_small():
    from hairmuse.core.knowledge import get_style

    profile = build_profile(
        {
            "face_shape": "oval",
            "texture": "straight",
            "density": "medium",
            "hair_length": "chest",
            "daily_minutes": 0,
        }
    )
    result = recommend(profile, catalog=[get_style("soft-waves")])
    assert len(result.matches) == 1
    assert result.matches[0].compromise is True
    assert "maintenance_over_budget" in result.matches[0].compromise_reasons
    assert "备选" in result.diversity_note


def test_missing_profile_raises():
    with pytest.raises(ValueError):
        recommend(build_profile({"face_shape": "oval"}))


def test_invalid_enum_is_rejected():
    with pytest.raises(ProfileError):
        build_profile({"texture": "wavy2"})


def test_daily_minutes_bounds():
    with pytest.raises(ProfileError):
        build_profile({"daily_minutes": 999})
    with pytest.raises(ProfileError):
        build_profile({"daily_minutes": -1})


def test_min_longer_than_max_is_rejected():
    with pytest.raises(ProfileError):
        build_profile({"min_length": "chest", "max_length": "jaw"})


def test_unknown_field_is_rejected_with_hint():
    with pytest.raises(ProfileError) as exc:
        build_profile({"face_shape": "oval", "fringe": "yes"})
    assert "fringe" in str(exc.value)
