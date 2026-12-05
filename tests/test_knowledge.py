import pytest

from hairmuse.core.knowledge import KnowledgeError, get_style, load_catalog, search, styles
from hairmuse.core.types import FACES


def test_catalog_is_complete_and_unique():
    catalog = load_catalog()
    ids = [s["id"] for s in catalog["styles"]]
    assert len(ids) == len(set(ids))
    assert len(ids) >= 24


@pytest.mark.parametrize("shape", FACES)
def test_every_face_has_multiple_strong_matches(shape):
    strong = [s for s in styles() if s["face_fit"].get(shape, 0) >= 1]
    assert len(strong) >= 5, shape


def test_every_style_can_be_explained_to_a_stylist():
    for style in styles():
        assert style["risk"], style["id"]
        assert style["cut"]["length_ref"].strip()
        assert style["care"], style["id"]
        assert style["tags"], style["id"]


def test_search_filters_by_kind_and_keyword():
    fringe = search("刘海", kind="fringe")
    assert fringe
    assert all(item["kind"] == "fringe" for item in fringe)
    assert any("刘海" in item["name"] for item in fringe)
    assert search("不存在的关键词") == []


def test_get_style_unknown_raises():
    with pytest.raises(KnowledgeError):
        get_style("no-such-style")


def test_catalog_never_returns_mutating_shared_list():
    first = styles()
    first.pop()
    assert len(styles()) == len(load_catalog()["styles"])
