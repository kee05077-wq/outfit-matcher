import pytest

from outfit_matcher.wardrobe import Item
from outfit_matcher.matcher import recommend_outfits


def make_item(
    item_id,
    category,
    color,
    seasons=frozenset({
        "spring", "summer", "fall", "winter"
    }),
):
    return Item(
        id=item_id,
        category=category,
        subcategory="basic",
        brand="test",
        name=item_id,
        color=color,
        seasons=seasons,
    )


@pytest.fixture
def wardrobe():
    return [
        make_item("T1", "top", "white"),
        make_item("T2", "top", "navy"),
        make_item("B1", "bottom", "black"),
        make_item("B2", "bottom", "brown"),
        make_item("S1", "shoes", "white"),
        make_item("S2", "shoes", "red"),
        make_item("O1", "outer", "black"),
        make_item("A1", "accessory", "silver"),
    ]


def test_recommend_outfits_returns_complete_outfits(wardrobe):
    results = recommend_outfits(wardrobe)

    assert results

    for outfit in results:
        assert outfit.top.category == "top"
        assert outfit.bottom.category == "bottom"
        assert outfit.shoes.category == "shoes"


def test_recommendations_respect_season(wardrobe):
    results = recommend_outfits(wardrobe, season="winter")

    assert results

    for outfit in results:
        for item in outfit.items:
            assert "winter" in item.seasons


def test_three_chromatic_groups_are_rejected():
    items = [
        make_item("T1", "top", "red"),
        make_item("B1", "bottom", "navy"),
        make_item("S1", "shoes", "green"),
    ]

    assert recommend_outfits(items) == []


def test_similar_colors_are_grouped():
    items = [
        make_item("T1", "top", "navy"),
        make_item("B1", "bottom", "indigo_denim"),
        make_item("S1", "shoes", "black"),
    ]

    results = recommend_outfits(items)

    assert len(results) == 1


def test_limit_controls_result_count(wardrobe):
    results = recommend_outfits(wardrobe, limit=2)

    assert len(results) <= 2


def test_invalid_season_raises_error(wardrobe):
    with pytest.raises(ValueError):
        recommend_outfits(wardrobe, season="autumn")


def test_invalid_limit_raises_error(wardrobe):
    with pytest.raises(ValueError):
        recommend_outfits(wardrobe, limit=0)


def test_missing_required_category_returns_empty_list():
    items = [
        make_item("T1", "top", "white"),
        make_item("B1", "bottom", "black"),
    ]

    assert recommend_outfits(items) == []
