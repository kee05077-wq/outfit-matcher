from pathlib import Path

import pytest

from outfit_matcher.matcher import Outfit, recommend, score, violations
from outfit_matcher.wardrobe import Item, find, load_wardrobe

CSV = Path(__file__).resolve().parents[1] / "data" / "wardrobe.csv"


def item(id, category, sub, color, seasons=("winter",)):
    return Item(id, category, sub, "", id, color, frozenset(seasons))


@pytest.fixture(scope="module")
def wardrobe():
    return load_wardrobe(CSV)


def test_csv_loads(wardrobe):
    assert len(wardrobe) > 50
    assert {it.category for it in wardrobe} == {"outer", "top", "bottom", "shoes", "accessory"}


def test_three_colors_is_rejected():
    o = Outfit(
        item("O", "outer", "coat", "navy"),
        item("T", "top", "knit", "brown"),
        item("B", "bottom", "fatigue", "olive"),
        item("S", "shoes", "derby", "black"),
    )
    assert any("유채색" in v for v in violations(o, "winter"))


def test_white_bottom_in_winter_is_rejected():
    o = Outfit(None, item("T", "top", "knit", "black"),
               item("B", "bottom", "easy_pants", "white"), item("S", "shoes", "derby", "black"))
    assert violations(o, "winter")
    assert not violations(o, "summer")


def test_hoodie_under_mouton_is_rejected():
    o = Outfit(item("O", "outer", "mouton", "black"), item("T", "top", "hoodie", "gray"),
               item("B", "bottom", "jeans", "black"), item("S", "shoes", "derby", "black"))
    assert violations(o, "winter")


def test_brown_top_with_beige_bottom_scores_lower():
    base = dict(outer=None, shoes=item("S", "shoes", "derby", "black"))
    weak = Outfit(top=item("T", "top", "knit", "brown"), bottom=item("B", "bottom", "chino", "beige"), **base)
    good = Outfit(top=item("T", "top", "knit", "brown"), bottom=item("B", "bottom", "slacks", "gray"), **base)
    assert score(weak)[0] < score(good)[0]


def test_recommend_respects_fixed_outer_and_rules(wardrobe):
    outfits = recommend(wardrobe, "winter", outer_id="O02", limit=5)
    assert outfits
    for o in outfits:
        assert o.outer.id == "O02"
        assert not violations(o, "winter")
        assert "winter" in o.top.seasons


def test_recommend_is_sorted_and_tops_are_unique(wardrobe):
    outfits = recommend(wardrobe, "fall", limit=8)
    scores = [o.score for o in outfits]
    assert scores == sorted(scores, reverse=True)
    assert len({o.top.id for o in outfits}) == len(outfits)


def test_summer_has_no_outer(wardrobe):
    assert all(o.outer is None for o in recommend(wardrobe, "summer"))


def test_find_unknown_id(wardrobe):
    with pytest.raises(KeyError):
        find(wardrobe, "ZZZ")
