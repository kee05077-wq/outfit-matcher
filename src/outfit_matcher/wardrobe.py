"""Load and filter the wardrobe CSV."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from .colors import PALETTE

CATEGORIES = ("outer", "top", "bottom", "shoes", "accessory")
SEASONS = ("spring", "summer", "fall", "winter")


@dataclass(frozen=True)
class Item:
    id: str
    category: str
    subcategory: str
    brand: str
    name: str
    color: str
    seasons: frozenset[str]

    def label(self) -> str:
        return f"{self.id} {PALETTE[self.color].korean} {self.name}"


def load_wardrobe(path: str | Path) -> list[Item]:
    items = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row["category"] not in CATEGORIES:
                raise ValueError(f"{row['id']}: unknown category {row['category']!r}")
            if row["color"] not in PALETTE:
                raise ValueError(f"{row['id']}: unknown color {row['color']!r}")
            seasons = frozenset(s.strip() for s in row["season"].split(";") if s.strip())
            if not seasons <= set(SEASONS):
                raise ValueError(f"{row['id']}: unknown season in {row['season']!r}")
            items.append(
                Item(
                    id=row["id"],
                    category=row["category"],
                    subcategory=row["subcategory"],
                    brand=row["brand"],
                    name=row["name"],
                    color=row["color"],
                    seasons=seasons,
                )
            )
    return items


def by_category(items: list[Item], category: str, season: str | None = None) -> list[Item]:
    return [
        it
        for it in items
        if it.category == category and (season is None or season in it.seasons)
    ]


def find(items: list[Item], item_id: str) -> Item:
    for it in items:
        if it.id == item_id:
            return it
    raise KeyError(item_id)
