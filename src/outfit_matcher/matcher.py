"""Rule-based outfit matching.

An outfit is (outer?, top, bottom, shoes). Hard rules drop bad combinations;
soft rules give a score so the best outfits come first.
"""

from __future__ import annotations

import itertools
from itertools import product
from dataclasses import dataclass, field

from .colors import color_group, is_chromatic
from .wardrobe import SEASONS, Item, by_category

MAX_COLORS = 2  # chromatic color groups allowed in one outfit

# How dressy each subcategory is: 0 casual .. 2 dressy.
FORMALITY = {
    # outer
    "coat": 2, "mouton": 1, "down_parka": 0, "long_padding": 0,
    "hood_zipup": 0, "nylon_jacket": 1,
    # top
    "mockneck_knit": 2, "knit": 2, "shirt": 2, "short_shirt": 1,
    "longsleeve": 1, "crop_longsleeve": 1, "short_knit": 1, "tshirt": 1,
    "hoodie": 0, "sweatshirt": 0,
    # bottom
    "slacks": 2, "chino": 1, "jeans": 1, "fatigue": 1, "cargo": 0,
    "linen_pants": 1, "easy_pants": 0, "sweatpants": 0, "shorts": 0,
    # shoes
    "derby": 2, "sneakers": 0,
}

# Layering that does not work: (outer subcategory, top subcategory).
BAD_LAYERS = {
    ("mouton", "hoodie"),  # high-neck jacket squashes the hood
    ("coat", "hoodie"),
}

# Color pairs that read as dated or muddy when used as top + bottom.
WEAK_PAIRS = {
    frozenset({"brown", "beige"}),
}

WARM_WEATHER = {"summer"}


@dataclass
class Outfit:
    outer: Item | None
    top: Item
    bottom: Item
    shoes: Item
    score: float = 0.0
    reasons: list[str] = field(default_factory=list)

    def items(self) -> list[Item]:
        return [it for it in (self.outer, self.top, self.bottom, self.shoes) if it]

    def chromatic_groups(self) -> set[str]:
        return {color_group(it.color) for it in self.items() if is_chromatic(it.color)}

    def key(self) -> tuple[str, ...]:
        return tuple(it.id for it in self.items())


def violations(outfit: Outfit, season: str, max_colors: int = MAX_COLORS) -> list[str]:
    """Hard-rule violations. Empty list = allowed."""
    out = []
    groups = outfit.chromatic_groups()
    if len(groups) > max_colors:
        out.append(f"유채색 {len(groups)}개({', '.join(sorted(groups))}) > {max_colors}")
    if season == "winter" and outfit.bottom.color in {"white", "ivory"}:
        out.append("겨울에 흰색 계열 하의")
    if outfit.outer and (outfit.outer.subcategory, outfit.top.subcategory) in BAD_LAYERS:
        out.append(f"{outfit.outer.subcategory} 안에 {outfit.top.subcategory}")
    if season not in WARM_WEATHER and outfit.bottom.subcategory == "shorts":
        out.append("추운 계절에 반바지")
    return out


def score(outfit: Outfit, weak_pairs=WEAK_PAIRS) -> tuple[float, list[str]]:
    """Higher is better. Returns (score, human-readable reasons)."""
    s = 0.0
    why = []

    n_colors = len(outfit.chromatic_groups())
    if n_colors == 0:
        s += 1.0
        why.append("무채색 모노톤")
    elif n_colors == 1:
        s += 1.5
        why.append("포인트 색 하나")
    else:
        s += 0.5

    pair = frozenset({color_group(outfit.top.color), color_group(outfit.bottom.color)})
    if pair in weak_pairs:
        s -= 1.5
        why.append("상·하의 톤온톤이 탁함")
    if outfit.top.color == outfit.bottom.color and is_chromatic(outfit.top.color):
        s -= 0.5
        why.append("상·하의 같은 유채색")

    levels = [FORMALITY.get(it.subcategory, 1) for it in outfit.items()]
    spread = max(levels) - min(levels)
    if spread == 0:
        s += 1.0
        why.append("격식 수준이 고름")
    elif spread == 2:
        s -= 0.5
        why.append("격식 차이가 큼")

    # Contrast: a light piece against dark pieces reads cleaner.
    lights = {"white", "ivory", "beige", "skyblue", "lightblue_denim", "silver"}
    has_light = any(it.color in lights for it in outfit.items())
    has_dark = any(it.color in {"black", "charcoal", "navy", "indigo_denim"} for it in outfit.items())
    if has_light and has_dark:
        s += 0.5
        why.append("명암 대비")

    return s, why


def recommend(
    items: list[Item],
    season: str,
    outer_id: str | None = None,
    top_id: str | None = None,
    bottom_id: str | None = None,
    limit: int = 5,
    max_per_top: int = 1,
    max_colors: int = MAX_COLORS,
    weak_pairs=WEAK_PAIRS,
    recent: set[tuple[str, ...]] | None = None,
) -> list[Outfit]:
    """Best outfits for the season. Fix any piece by id to build around it.

    recent: (top id, bottom id) pairs worn lately; they get a small penalty.
    """
    def pick(category: str, fixed: str | None) -> list[Item]:
        pool = by_category(items, category, season)
        if fixed:
            pool = [it for it in items if it.id == fixed]
            if not pool:
                raise KeyError(fixed)
        return pool

    outers: list[Item | None] = pick("outer", outer_id)
    if season in WARM_WEATHER and not outer_id:
        outers = [None]
    tops = pick("top", top_id)
    bottoms = pick("bottom", bottom_id)
    shoes = pick("shoes", None)

    results = []
    for outer, top, bottom, shoe in itertools.product(outers, tops, bottoms, shoes):
        outfit = Outfit(outer, top, bottom, shoe)
        if violations(outfit, season, max_colors):
            continue
        outfit.score, outfit.reasons = score(outfit, weak_pairs)
        if recent and (top.id, bottom.id) in recent:
            outfit.score -= 1.0
            outfit.reasons.append("최근에 입은 조합")
        results.append(outfit)

    results.sort(key=lambda o: (-o.score, o.key()))

    picked, per_top = [], {}
    for o in results:
        if per_top.get(o.top.id, 0) >= max_per_top:
            continue
        per_top[o.top.id] = per_top.get(o.top.id, 0) + 1
        picked.append(o)
        if len(picked) >= limit:
            break
    return picked


# --- Simple API (feature/matcher, #13) -----------------------------------
# recommend_outfits() keeps the first matcher interface: color rule only,
# optional outer and accessory. The web app uses recommend() above.
@dataclass(frozen=True)
class BasicOutfit:
    """A recommended outfit."""

    top: Item
    bottom: Item
    shoes: Item
    outer: Item | None = None
    accessory: Item | None = None
    score: int = 100

    @property
    def items(self) -> tuple[Item, ...]:
        """Return all items included in the outfit."""
        return tuple(
            item
            for item in (
                self.top,
                self.bottom,
                self.shoes,
                self.outer,
                self.accessory,
            )
            if item is not None
        )


def _compatible_colors(items: list[Item]) -> bool:
    """Allow at most two distinct chromatic color groups."""

    groups = {
        color_group(item.color)
        for item in items
        if is_chromatic(item.color)
    }

    return len(groups) <= 2


def _outfit_score(items: list[Item]) -> int:
    """Score an outfit based on its color combination."""

    groups = {
        color_group(item.color)
        for item in items
        if is_chromatic(item.color)
    }

    if len(groups) <= 1:
        return 100

    return 80


def recommend_outfits(
    items: list[Item],
    season: str | None = None,
    limit: int = 10,
) -> list[BasicOutfit]:
    """Generate and rank outfits using simple coordination rules."""

    if season is not None and season not in SEASONS:
        raise ValueError(f"Unknown season: {season}")

    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise ValueError("limit must be a positive integer")

    # Filter clothes by season.
    available = [
        item for item in items
        if season is None or season in item.seasons
    ]

    # Separate clothes by category.
    tops = [i for i in available if i.category == "top"]
    bottoms = [i for i in available if i.category == "bottom"]
    shoes = [i for i in available if i.category == "shoes"]
    outers = [i for i in available if i.category == "outer"]
    accessories = [i for i in available if i.category == "accessory"]

    # A complete outfit requires top, bottom, and shoes.
    if not tops or not bottoms or not shoes:
        return []

    results = []

    # Outerwear and accessories are optional.
    for top, bottom, shoe, outer, accessory in product(
        tops,
        bottoms,
        shoes,
        [None] + outers,
        [None] + accessories,
    ):
        outfit_items = [
            item for item in (top, bottom, shoe, outer, accessory)
            if item is not None
        ]

        # Do not use the same item twice.
        ids = [item.id for item in outfit_items]
        if len(ids) != len(set(ids)):
            continue

        # Apply color coordination rules.
        if not _compatible_colors(outfit_items):
            continue

        results.append(
            BasicOutfit(
                top=top,
                bottom=bottom,
                shoes=shoe,
                outer=outer,
                accessory=accessory,
                score=_outfit_score(outfit_items),
            )
        )

    # Higher-scoring outfits first.
    results.sort(
        key=lambda outfit: (
            -outfit.score,
            tuple(item.id for item in outfit.items),
        )
    )

    return results[:limit]
