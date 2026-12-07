"""Rule-based outfit matching and recommendation."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import product

from .colors import color_group, is_chromatic
from .wardrobe import Item, SEASONS


@dataclass(frozen=True)
class Outfit:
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
) -> list[Outfit]:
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
            Outfit(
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
