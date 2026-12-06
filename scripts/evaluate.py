"""Measure photo analysis accuracy against the wardrobe CSV.

Put photos named by item id (e.g. T05.jpg) in a folder, then:

    python scripts/evaluate.py path/to/photos

Photos are not part of this repository (privacy and image copyright).
Color counts as correct when it falls in the same color group
(e.g. navy vs indigo denim, gray vs charcoal).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from outfit_matcher.analyze import analyze  # noqa: E402
from outfit_matcher.colors import color_group, read_image  # noqa: E402
from outfit_matcher.wardrobe import load_wardrobe  # noqa: E402

LOOSE = {"charcoal": "gray", "silver": "gray"}


def loose_group(name: str) -> str:
    g = color_group(name)
    return LOOSE.get(g, g)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("photos", type=Path)
    p.add_argument("--csv", type=Path, default=Path(__file__).resolve().parents[1] / "data" / "wardrobe.csv")
    p.add_argument("--skip", nargs="*", default=[], help="ids whose photo shows a different item")
    args = p.parse_args()

    truth = {it.id: it for it in load_wardrobe(args.csv)}
    n = cat = sub = col = grp = 0
    for path in sorted(args.photos.iterdir()):
        if path.stem not in truth or path.stem in args.skip:
            continue
        img = read_image(path)
        if img is None:
            continue
        it = truth[path.stem]
        r = analyze(path, img)
        n += 1
        cat += r.prediction.category == it.category
        sub += r.prediction.subcategory == it.subcategory
        col += r.color == it.color
        grp += loose_group(r.color) == loose_group(it.color)
        mark = "OK" if loose_group(r.color) == loose_group(it.color) else "--"
        print(f"{it.id:4} {it.category:9} {it.subcategory:16} {it.color:16} | "
              f"{r.prediction.category:9} {r.prediction.subcategory:16} {r.color:16} {mark}")

    if not n:
        print("no matching photos")
        return 1
    print(f"\nphotos: {n}")
    print(f"category    {cat / n:6.1%}")
    print(f"subcategory {sub / n:6.1%}")
    print(f"color exact {col / n:6.1%}")
    print(f"color group {grp / n:6.1%}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
