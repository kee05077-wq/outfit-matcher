"""Import clothes from a shopping site page (cart, order list, product page).

The user opens the page while logged in, copies the page source (F12 ->
Elements -> copy outerHTML, or Ctrl+U) and pastes it into the site. We never
log in or send the user's cookies anywhere; we only read the pasted HTML.

Steps
1. Find product candidates: JSON-LD, embedded JSON (`__NEXT_DATA__` etc.),
   images with alt text, and links to product pages.
2. Guess category / subcategory / color from the product name and option
   text with a Korean + English keyword dictionary.
3. If the color is still unknown, the caller may download the product image
   (public URL) and run the photo analyzer (OpenCV + CLIP).
"""

from __future__ import annotations

import json
import re
import urllib.request
from dataclasses import dataclass, field
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urljoin

# (keywords, category, subcategory). First match wins, so specific words come first.
GARMENT_RULES: list[tuple[tuple[str, ...], str, str]] = [
    (("롱패딩", "long padding", "long puffer"), "outer", "long_padding"),
    (("무스탕", "무톤", "mouton", "shearling"), "outer", "mouton"),
    (("패딩", "다운", "푸퍼", "puffer", "down jacket", "parka", "파카"), "outer", "down_parka"),
    (("코트", "coat", "발마칸", "balmacaan", "피코트"), "outer", "coat"),
    (("후드집업", "후드 집업", "후드짚업", "zip-up hood", "hood zip", "zip hoodie"), "outer", "hood_zipup"),
    (("자켓", "재킷", "jacket", "블루종", "blouson", "점퍼", "jumper", "바람막이"), "outer", "nylon_jacket"),
    (("가디건", "cardigan"), "top", "knit"),
    (("모크넥", "mock neck", "mockneck"), "top", "mockneck_knit"),
    (("니트", "스웨터", "knit", "sweater", "터틀넥", "turtleneck", "폴라"), "top", "knit"),
    (("후드티", "후디", "hoodie", "후드 스웻", "후드"), "top", "hoodie"),
    (("맨투맨", "스웨트셔츠", "sweatshirt", "crewneck sweat"), "top", "sweatshirt"),
    (("반팔 셔츠", "반팔셔츠", "short sleeve shirt", "short shirts"), "top", "short_shirt"),
    (("셔츠", "shirt", "남방", "옥스포드", "oxford"), "top", "shirt"),
    (("크롭 긴팔", "crop long"), "top", "crop_longsleeve"),
    (("긴팔", "롱슬리브", "long sleeve", "longsleeve", "l/s"), "top", "longsleeve"),
    (("반팔", "티셔츠", "t-shirt", "tee", "half t", "반소매"), "top", "tshirt"),
    (("청바지", "데님", "denim", "jeans", "진 "), "bottom", "jeans"),
    (("슬랙스", "slacks", "트라우저", "trousers"), "bottom", "slacks"),
    (("치노", "chino"), "bottom", "chino"),
    (("퍼티그", "fatigue"), "bottom", "fatigue"),
    (("카고", "cargo"), "bottom", "cargo"),
    (("반바지", "쇼츠", "shorts", "하프 팬츠"), "bottom", "shorts"),
    (("스웨트팬츠", "스웨트 팬츠", "트레이닝", "조거", "sweatpants", "jogger", "training pants"), "bottom", "sweatpants"),
    (("이지팬츠", "이지 팬츠", "밴딩 팬츠", "easy pants"), "bottom", "easy_pants"),
    (("팬츠", "바지", "pants"), "bottom", "chino"),
    (("더비", "derby", "옥스퍼드 슈즈", "1461"), "shoes", "derby"),
    (("로퍼", "loafer"), "shoes", "loafers"),
    (("부츠", "boots", "워커"), "shoes", "boots"),
    (("스니커즈", "sneakers", "운동화", "포스 1", "air force", "올드스쿨", "old skool"), "shoes", "sneakers"),
    (("머플러", "목도리", "스카프", "muffler", "scarf"), "accessory", "muffler"),
    (("넥워머", "neck warmer"), "accessory", "neck_warmer"),
    (("벨트", "belt"), "accessory", "belt"),
    (("가방", "백팩", "토트", "크로스백", "bag", "tote"), "accessory", "bag"),
    (("캡", "모자", "비니", "버킷햇", "cap", "beanie", "bucket"), "accessory", "cap"),
    (("시계", "watch"), "accessory", "watch"),
    (("뱅글", "팔찌", "bangle", "bracelet"), "accessory", "bangle"),
    (("반지", "ring"), "accessory", "ring"),
    (("목걸이", "necklace"), "accessory", "necklace"),
]

# (keywords, palette color). Specific words first ("다크 네이비" before "네이비").
COLOR_RULES: list[tuple[tuple[str, ...], str]] = [
    (("연청", "light blue denim", "light wash", "라이트 블루", "light blue"), "lightblue_denim"),
    (("중청", "미디엄 블루", "medium blue", "mid blue"), "blue_denim"),
    (("진청", "생지", "인디고", "raw denim", "indigo", "dark blue", "원워시", "one wash"), "indigo_denim"),
    (("흑청", "워시드 블랙", "washed black"), "black"),
    (("멜란지", "melange", "그레이", "회색", "grey", "gray"), "gray"),
    (("차콜", "charcoal"), "charcoal"),
    (("블랙", "검정", "black", "noir"), "black"),
    (("화이트", "흰색", "white"), "white"),
    (("아이보리", "크림", "ivory", "cream", "오트밀", "oatmeal"), "ivory"),
    (("베이지", "beige", "샌드", "sand", "내추럴", "natural"), "beige"),
    (("토프", "taupe"), "taupe"),
    (("브라운", "갈색", "brown", "카멜", "camel", "모카", "mocha", "초코"), "brown"),
    (("카키", "khaki"), "khaki"),
    (("올리브", "olive"), "olive"),
    (("버건디", "와인", "burgundy", "wine", "maroon"), "burgundy"),
    (("네이비", "곤색", "navy"), "navy"),
    (("스카이블루", "스카이 블루", "하늘", "sky blue", "skyblue", "블루", "blue"), "skyblue"),
    (("레드", "빨강", "red"), "red"),
    (("그린", "초록", "green", "민트", "mint"), "green"),
    (("옐로", "노랑", "yellow", "머스타드", "mustard"), "yellow"),
    (("핑크", "분홍", "pink"), "pink"),
    (("실버", "silver"), "silver"),
]

DEFAULT_SEASONS = {
    "coat": {"fall", "winter"}, "mouton": {"winter"}, "down_parka": {"winter"},
    "long_padding": {"winter"}, "hood_zipup": {"spring", "fall"}, "nylon_jacket": {"spring", "fall"},
    "knit": {"fall", "winter"}, "mockneck_knit": {"fall", "winter"}, "hoodie": {"spring", "fall"},
    "sweatshirt": {"spring", "fall", "winter"}, "shirt": {"spring", "fall"},
    "short_shirt": {"summer"}, "tshirt": {"summer"}, "shorts": {"summer"},
    "longsleeve": {"spring", "fall", "winter"}, "crop_longsleeve": {"spring", "fall", "winter"},
    "muffler": {"fall", "winter"}, "neck_warmer": {"winter"},
}
ALL_SEASONS = {"spring", "summer", "fall", "winter"}

PRODUCT_LINK = re.compile(r"/(goods|product|products|item|items|detail|p)/[\w-]+|product_no=|goodsNo=|itemId=", re.I)
NOISE = re.compile(r"(로고|logo|banner|배너|icon|아이콘|쿠폰|coupon|이벤트|event|광고|sprite|프로필|profile)", re.I)


@dataclass
class Candidate:
    name: str
    brand: str = ""
    option: str = ""
    image: str = ""
    url: str = ""
    category: str | None = None
    subcategory: str | None = None
    color: str | None = None
    seasons: set[str] = field(default_factory=set)
    source: str = ""

    def text(self) -> str:
        return f"{self.brand} {self.name} {self.option}"


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", unescape(s or "")).strip()


def guess_garment(text: str) -> tuple[str, str] | None:
    t = f" {text.lower()} "
    for words, cat, sub in GARMENT_RULES:
        if any(w in t for w in words):
            return cat, sub
    return None


def guess_color(text: str, subcategory: str | None = None) -> str | None:
    t = text.lower()
    for words, color in COLOR_RULES:
        if any(w in t for w in words):
            if color == "skyblue" and subcategory == "jeans":
                return "blue_denim"
            return color
    return None


def classify(c: Candidate) -> Candidate:
    g = guess_garment(c.name) or guess_garment(c.text())
    if g:
        c.category, c.subcategory = g
    # Option text ("색상: 네이비 / 사이즈: L") is more reliable than the name.
    c.color = guess_color(c.option, c.subcategory) or guess_color(c.name, c.subcategory)
    c.seasons = set(DEFAULT_SEASONS.get(c.subcategory or "", ALL_SEASONS))
    return c


# ---------- HTML parsing ----------

class _Collector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.images: list[tuple[str, str]] = []      # (src, alt)
        self.links: list[tuple[str, str]] = []       # (href, text)
        self.scripts: list[tuple[str, str]] = []     # (type/id, body)
        self._a: list | None = None
        self._script: list | None = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "img":
            src = a.get("src") or a.get("data-src") or a.get("data-original") or ""
            alt = a.get("alt") or a.get("title") or ""
            self.images.append((src, alt))
            if self._a is not None and alt:
                self._a[1].append(alt)
        elif tag == "a":
            self._a = [a.get("href") or "", []]
        elif tag == "script":
            self._script = [a.get("type") or a.get("id") or "", []]

    def handle_endtag(self, tag):
        if tag == "a" and self._a is not None:
            self.links.append((self._a[0], _norm(" ".join(self._a[1]))))
            self._a = None
        elif tag == "script" and self._script is not None:
            self.scripts.append((self._script[0], "".join(self._script[1])))
            self._script = None

    def handle_data(self, data):
        if self._script is not None:
            self._script[1].append(data)
        elif self._a is not None:
            self._a[1].append(data)


_NAME_KEYS = ("goodsName", "productName", "goods_nm", "itemName", "product_name", "goodsNm", "name")
_BRAND_KEYS = ("brandName", "brand", "brandNm", "brand_name")
_OPTION_KEYS = ("optionName", "option", "optionValue", "options", "goodsOption", "option_name", "optionText")
_IMAGE_KEYS = ("imageUrl", "image", "thumbnail", "goodsImage", "thumbnailUrl", "img", "imageURL")


def _first(d: dict, keys) -> str:
    for k in keys:
        v = d.get(k)
        if isinstance(v, str) and v.strip():
            return v
        if isinstance(v, dict):
            inner = v.get("name") or v.get("value")
            if isinstance(inner, str):
                return inner
        if isinstance(v, list) and v and all(isinstance(x, str) for x in v):
            return " / ".join(v)
    return ""


def _walk_json(node, out: list[Candidate], depth: int = 0):
    if depth > 30:
        return
    if isinstance(node, dict):
        name = _first(node, _NAME_KEYS)
        if name and (guess_garment(name) or any(k in node for k in _BRAND_KEYS + _OPTION_KEYS)):
            out.append(Candidate(
                name=_norm(name), brand=_norm(_first(node, _BRAND_KEYS)),
                option=_norm(_first(node, _OPTION_KEYS)), image=_first(node, _IMAGE_KEYS),
                url=node.get("url") or node.get("link") or "", source="json",
            ))
        for v in node.values():
            _walk_json(v, out, depth + 1)
    elif isinstance(node, list):
        for v in node:
            _walk_json(v, out, depth + 1)


def _json_blobs(scripts: list[tuple[str, str]]):
    for kind, body in scripts:
        body = body.strip()
        if not body:
            continue
        if "json" in kind.lower() or kind == "__NEXT_DATA__":
            try:
                yield json.loads(body)
                continue
            except ValueError:
                pass
        # window.__STATE__ = {...};
        for m in re.finditer(r"=\s*(\{.*?\})\s*;?\s*$", body, re.S):
            try:
                yield json.loads(m.group(1))
            except ValueError:
                pass


def extract(html: str, base_url: str = "") -> list[Candidate]:
    """Product candidates from pasted page source or plain text."""
    found: list[Candidate] = []
    if "<" not in html:  # plain text copied from the page
        for line in html.splitlines():
            line = _norm(line)
            if 4 <= len(line) <= 120 and guess_garment(line):
                found.append(Candidate(name=line, source="text"))
        return _dedupe([classify(c) for c in found])

    p = _Collector()
    p.feed(html)

    for blob in _json_blobs(p.scripts):
        _walk_json(blob, found)

    for href, text in p.links:
        if text and PRODUCT_LINK.search(href) and not NOISE.search(text) and 4 <= len(text) <= 150:
            found.append(Candidate(name=text, url=urljoin(base_url, href), source="link"))

    for src, alt in p.images:
        alt = _norm(alt)
        if alt and not NOISE.search(alt) and 4 <= len(alt) <= 150 and guess_garment(alt):
            found.append(Candidate(name=alt, image=urljoin(base_url, src), source="image"))

    # Attach images to text-only candidates with the same name.
    imgs = {_norm(alt): urljoin(base_url, src) for src, alt in p.images if alt}
    for c in found:
        if not c.image and c.name in imgs:
            c.image = imgs[c.name]
        if c.image.startswith("//"):
            c.image = "https:" + c.image

    return _dedupe([classify(c) for c in found if guess_garment(c.text())])


def _dedupe(cands: list[Candidate]) -> list[Candidate]:
    """Merge the same product found by several methods; keep the richest record."""
    best: dict[str, Candidate] = {}
    for c in cands:
        key = re.sub(r"[^0-9a-z가-힣]", "", c.name.lower())[:40]
        if not key:
            continue
        old = best.get(key)
        if old is None:
            best[key] = c
            continue
        for f in ("brand", "option", "image", "url"):
            if not getattr(old, f) and getattr(c, f):
                setattr(old, f, getattr(c, f))
        if not old.color and c.color:
            old.color = c.color
    return list(best.values())


def download_image(url: str, dest, max_bytes: int = 8 * 1024 * 1024, timeout: int = 10) -> bool:
    """Fetch a public product image (no cookies are sent)."""
    if not url.startswith(("http://", "https://")):
        return False
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (outfit-matcher)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read(max_bytes + 1)
    except Exception:
        return False
    if len(data) > max_bytes or len(data) < 100:
        return False
    with open(dest, "wb") as f:
        f.write(data)
    return True
