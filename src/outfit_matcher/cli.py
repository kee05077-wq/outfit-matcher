"""Command line interface.

    python -m outfit_matcher recommend --season winter
    python -m outfit_matcher recommend --season winter --outer O08
    python -m outfit_matcher analyze photo.jpg
    python -m outfit_matcher check O02 T02 B01 S01 --season winter
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .colors import PALETTE
from .matcher import Outfit, recommend, score, violations
from .wardrobe import SEASONS, find, load_wardrobe

DATA = Path(__file__).resolve().parents[2] / "data"
DEFAULT_CSV = DATA / "wardrobe.csv"
DEFAULT_REFS = DATA / "measurements.csv"  # personal, git-ignored
DEFAULT_REFS_EXAMPLE = DATA / "measurements.example.csv"


def _print_outfit(i: int, o: Outfit) -> None:
    colors = ", ".join(sorted(o.chromatic_groups())) or "없음"
    print(f"{i}. 점수 {o.score:.1f}  (유채색: {colors})")
    for it in o.items():
        print(f"   - [{it.category:6}] {it.label()}")
    if o.reasons:
        print(f"   이유: {' / '.join(o.reasons)}")


def cmd_recommend(args) -> int:
    items = load_wardrobe(args.csv)
    outfits = recommend(
        items, args.season, outer_id=args.outer, top_id=args.top,
        bottom_id=args.bottom, limit=args.limit,
    )
    if not outfits:
        print("조건에 맞는 코디가 없습니다.")
        return 1
    for i, o in enumerate(outfits, 1):
        _print_outfit(i, o)
    return 0


def cmd_check(args) -> int:
    items = load_wardrobe(args.csv)
    picked = [find(items, i) for i in args.ids]
    by_cat = {it.category: it for it in picked}
    missing = [c for c in ("top", "bottom", "shoes") if c not in by_cat]
    if missing:
        print(f"빠진 종류: {', '.join(missing)}")
        return 2
    o = Outfit(by_cat.get("outer"), by_cat["top"], by_cat["bottom"], by_cat["shoes"])
    bad = violations(o, args.season)
    o.score, o.reasons = score(o)
    _print_outfit(1, o)
    if bad:
        print("규칙 위반: " + " / ".join(bad))
        return 1
    print("규칙 통과")
    return 0


def cmd_analyze(args) -> int:
    from .analyze import analyze
    from .classifier import DEFAULT_MODEL
    from .colors import nearest_color, read_image

    img = read_image(args.image)
    if img is None:
        print(f"이미지를 읽을 수 없습니다: {args.image}")
        return 2

    result = analyze(args.image, img, args.model or DEFAULT_MODEL)
    pred = result.prediction
    print("색 군집 (OpenCV GrabCut + K-means):")
    for rgb, share in result.clusters:
        name = nearest_color(rgb)
        print(f"  {share:5.1%}  RGB{rgb} ~ {PALETTE[name].korean}")
    print(f"종류 (CLIP zero-shot): {pred.category} {pred.category_score:.0%}"
          f" / {pred.subcategory} {pred.subcategory_score:.0%}")
    top3 = ", ".join(f"{PALETTE[c].korean} {p:.0%}" for c, p in result.color_scores[:3])
    print(f"색 (OpenCV x CLIP): {top3}")
    print(f"CSV 한 줄 예시: {result.csv_row()}")
    return 0


FIELD_KO = {
    "length": "총장", "shoulder": "어깨", "chest": "가슴", "sleeve": "소매",
    "waist": "허리", "hip": "엉덩이", "thigh": "허벅지", "rise": "밑위", "hem": "밑단",
    "wrist_reach": "손목위치",
}


def cmd_size(args) -> int:
    from .sizing import load_references, load_size_chart, recommend_size

    ref_path = args.refs
    if not ref_path.exists():
        ref_path = DEFAULT_REFS_EXAMPLE
        print(f"내 기준 옷 파일이 없어 예시 파일을 씁니다: {ref_path.name}")
        print(f"  ({DEFAULT_REFS.name}를 만들면 그걸 씁니다. 이 파일은 git에 올라가지 않습니다.)")
    refs = load_references(ref_path)
    if args.kind not in refs:
        print(f"기준 옷 종류 {args.kind!r}가 없습니다. 있는 종류: {', '.join(refs)}")
        return 2
    ref = refs[args.kind]
    results = recommend_size(load_size_chart(args.chart), ref)

    print(f"기준 옷: {ref.name}")
    for i, r in enumerate(results):
        tag = "추천" if i == 0 else "    "
        print(f"\n[{tag}] {r.size}  (벌점 {r.penalty:.1f})")
        for name, value, diff, verdict in r.rows:
            print(f"   {FIELD_KO.get(name, name):5} {value:6.1f}  기준 대비 {diff:+5.1f}  {verdict}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="outfit_matcher", description="옷장 코디 추천")
    p.add_argument("--csv", default=DEFAULT_CSV, type=Path, help="옷장 CSV 경로")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("recommend", help="계절별 코디 추천")
    r.add_argument("--season", choices=SEASONS, required=True)
    r.add_argument("--outer")
    r.add_argument("--top")
    r.add_argument("--bottom")
    r.add_argument("--limit", type=int, default=5)
    r.set_defaults(func=cmd_recommend)

    c = sub.add_parser("check", help="고른 옷 조합 점검")
    c.add_argument("ids", nargs="+")
    c.add_argument("--season", choices=SEASONS, required=True)
    c.set_defaults(func=cmd_check)

    a = sub.add_parser("analyze", help="옷 사진에서 종류·색 추출")
    a.add_argument("image", type=Path)
    a.add_argument("--model", help="Hugging Face CLIP 모델 이름")
    a.set_defaults(func=cmd_analyze)

    z = sub.add_parser("size", help="상품 사이즈표를 내 기준 옷과 비교해 사이즈 추천")
    z.add_argument("chart", type=Path, help="사이즈표 CSV (size,length,shoulder,... 열)")
    z.add_argument("--kind", required=True,
                   help="비교할 기준 옷 종류 (outer, coat, knit, hoodie, zipup, sweatshirt, tshirt, shirt, pants)")
    z.add_argument("--refs", type=Path, default=DEFAULT_REFS, help="기준 옷 실측 CSV")
    z.set_defaults(func=cmd_size)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
