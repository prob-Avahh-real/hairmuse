from hairmuse.core.agent import DEMO_PAYLOAD, quick_consult
from hairmuse.core.card import render_card_html, render_markdown, render_watch_html


def test_card_escapes_model_copy():
    result = quick_consult(DEMO_PAYLOAD)
    result.llm_copy = '<script>alert("x")</script>'
    html = render_card_html(result, standalone=True)
    assert "<script>alert" not in html
    assert "&lt;script&gt;" in html


def test_card_contains_all_three_and_briefs():
    result = quick_consult(DEMO_PAYLOAD)
    html = render_card_html(result)
    for match in result.matches:
        assert match.name in html
    assert html.count("沙龙沟通卡") >= 3
    assert "先说风险" in html
    assert "量的口径" not in html


def test_standalone_html_has_doctype_and_css():
    result = quick_consult(DEMO_PAYLOAD)
    html = render_card_html(result, standalone=True)
    assert html.startswith("<!doctype html>")
    assert "--accent" in html
    assert '<meta name="viewport"' in html


def test_watch_view_is_compact():
    result = quick_consult(DEMO_PAYLOAD)
    html = render_watch_html(result)
    assert "HAIRMUSE" in html
    assert result.matches[0].name in html
    assert len(html) < 3000


def test_markdown_includes_care_and_checklist():
    result = quick_consult(DEMO_PAYLOAD)
    md = render_markdown(result)
    assert "沙龙沟通卡" in md
    assert "剪前确认" in md
    assert "回家怎么打理" in md
    assert result.matches[0].name in md
