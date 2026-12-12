"""AI stylist: free-text request -> outfit from the user's own wardrobe.

The rule engine (matcher.py) only ever picks clothes the user owns, so the
LLM cannot invent items. The LLM's job is to read the request, choose among
the top candidates and explain the choice in natural Korean.

Model: an open instruction model from the Hugging Face Hub, downloaded on
first use and cached locally (never committed to git). Override with the
OUTFIT_LLM environment variable. If it cannot load, a template answer is used.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from functools import lru_cache

from .colors import PALETTE
from .matcher import FORMALITY, MAX_COLORS, WEAK_PAIRS, Outfit, recommend
from .wardrobe import Item

DEFAULT_LLM = "Qwen/Qwen2.5-1.5B-Instruct"

SEASON_WORDS = {
    "spring": ["봄", "spring"],
    "summer": ["여름", "더운", "더워", "summer"],
    "fall": ["가을", "fall", "autumn", "쌀쌀"],
    "winter": ["겨울", "추운", "추워", "한파", "winter", "눈 오"],
}
OCCASION_WORDS = {
    "dressy": ["소개팅", "데이트", "면접", "발표", "결혼식", "격식", "약속", "모임", "힘준", "세련"],
    "casual": ["등교", "학교", "편한", "편하게", "동네", "운동", "캐주얼", "마트", "집 앞"],
}


@dataclass
class Request:
    text: str
    season: str
    occasion: str | None = None          # dressy / casual / None
    wanted_colors: list[str] = field(default_factory=list)
    fixed: dict[str, str] = field(default_factory=dict)  # category -> item id


@dataclass
class Answer:
    request: Request
    outfits: list[Outfit]
    chosen: int
    message: str
    engine: str


def parse_request(text: str, items: list[Item], default_season: str) -> Request:
    """Keyword parsing. Deterministic, so the result is easy to test and explain."""
    t = text.lower()
    season = next((s for s, ws in SEASON_WORDS.items() if any(w in t for w in ws)), default_season)
    occasion = next((o for o, ws in OCCASION_WORDS.items() if any(w in t for w in ws)), None)

    colors = [name for name, c in PALETTE.items() if c.korean in text or re.search(rf"\b{name}\b", t)]

    fixed = {}
    for it in items:
        if it.category in ("outer", "top", "bottom") and re.search(rf"\b{it.id.lower()}\b", t):
            fixed[it.category] = it.id
    return Request(text, season, occasion, colors, fixed)


def _occasion_bonus(o: Outfit, occasion: str | None) -> float:
    if not occasion:
        return 0.0
    avg = sum(FORMALITY.get(it.subcategory, 1) for it in o.items()) / len(o.items())
    return (avg - 1.0) if occasion == "dressy" else (1.0 - avg)


def candidates(req: Request, items: list[Item], max_colors: int = MAX_COLORS,
               weak_pairs=WEAK_PAIRS, recent=None, limit: int = 3) -> list[Outfit]:
    pool = recommend(items, req.season, outer_id=req.fixed.get("outer"), top_id=req.fixed.get("top"),
                     bottom_id=req.fixed.get("bottom"), limit=30, max_colors=max_colors,
                     weak_pairs=weak_pairs, recent=recent)
    for o in pool:
        bonus = _occasion_bonus(o, req.occasion)
        if req.wanted_colors and any(it.color in req.wanted_colors for it in o.items()):
            bonus += 1.0
        o.score += bonus
    pool.sort(key=lambda o: (-o.score, o.key()))
    return pool[:limit]


def describe(o: Outfit) -> str:
    return ", ".join(f"{PALETTE[it.color].korean} {it.name or it.subcategory}" for it in o.items())


def template_answer(req: Request, outfits: list[Outfit]) -> str:
    if not outfits:
        return "조건에 맞는 코디를 찾지 못했어요. 계절이나 고정한 옷을 바꿔 보세요."
    o = outfits[0]
    mood = {"dressy": "힘준 날", "casual": "편한 날"}.get(req.occasion, "")
    why = " / ".join(o.reasons) if o.reasons else "규칙을 모두 통과"
    head = f"{mood}에는 " if mood else ""
    return f"{head}{describe(o)} 조합을 추천해요. ({why})"


def build_prompt(req: Request, outfits: list[Outfit]) -> list[dict]:
    lines = [f"{i + 1}. {describe(o)} | 이유: {', '.join(o.reasons) or '-'}" for i, o in enumerate(outfits)]
    system = (
        "너는 친절한 한국어 패션 스타일리스트다. 사용자의 옷장에서 규칙 엔진이 고른 후보만 추천할 수 있다. "
        "후보에 없는 옷은 절대 말하지 마라. 답은 3문장 이내로 한다."
    )
    user = (
        f"요청: {req.text}\n\n후보 코디:\n" + "\n".join(lines) +
        "\n\n가장 어울리는 후보 번호를 첫 줄에 '번호: N' 형식으로 쓰고, 다음 줄부터 왜 어울리는지 설명해줘."
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


@lru_cache(maxsize=1)
def _load_llm(model_name: str):
    from transformers import AutoModelForCausalLM, AutoTokenizer

    tok = AutoTokenizer.from_pretrained(model_name)
    model = AutoModelForCausalLM.from_pretrained(model_name, torch_dtype="auto")
    model.eval()
    return tok, model


def generate(messages: list[dict], model_name: str, max_new_tokens: int = 160) -> str:
    import torch

    tok, model = _load_llm(model_name)
    inputs = tok.apply_chat_template(messages, add_generation_prompt=True, return_tensors="pt",
                                     return_dict=True)
    n = inputs["input_ids"].shape[1]
    with torch.no_grad():
        out = model.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False)
    return tok.decode(out[0, n:], skip_special_tokens=True).strip()


def parse_choice(text: str, n: int) -> tuple[int, str]:
    m = re.search(r"번호\s*[:：]?\s*(\d)", text) or re.search(r"(\d)\s*번", text)
    idx = int(m.group(1)) - 1 if m else 0
    if not 0 <= idx < n:
        idx = 0
    body = re.sub(r"^.*번호\s*[:：]?\s*\d\s*\n?", "", text, count=1).strip()
    return idx, body or text


def ask(text: str, items: list[Item], default_season: str, use_llm: bool = True,
        model_name: str | None = None, **kw) -> Answer:
    req = parse_request(text, items, default_season)
    outfits = candidates(req, items, **kw)
    if not outfits or not use_llm:
        return Answer(req, outfits, 0, template_answer(req, outfits), "규칙")
    model_name = model_name or os.environ.get("OUTFIT_LLM", DEFAULT_LLM)
    try:
        raw = generate(build_prompt(req, outfits), model_name)
        idx, body = parse_choice(raw, len(outfits))
        return Answer(req, outfits, idx, body, model_name)
    except Exception as e:  # no model / no network / out of memory
        msg = template_answer(req, outfits) + f"\n(LLM을 쓸 수 없어 규칙 결과만 보여드려요: {type(e).__name__})"
        return Answer(req, outfits, 0, msg, "규칙")
