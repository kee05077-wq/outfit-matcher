"""Zero-shot clothing classification with an open CLIP model.

Default model: openai/clip-vit-base-patch32 (MIT license) from the
Hugging Face Hub. It is downloaded on first use (~600 MB) and cached.
No training is needed: we compare the photo with text prompts.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from PIL import Image

DEFAULT_MODEL = "openai/clip-vit-base-patch32"

# category -> {subcategory: English prompt}
LABELS: dict[str, dict[str, str]] = {
    "outer": {
        "coat": "a long wool coat",
        "mouton": "a shearling leather jacket",
        "down_parka": "a puffer down parka",
        "long_padding": "a long padded winter coat",
        "hood_zipup": "a zip-up hoodie",
        "nylon_jacket": "a nylon bomber jacket",
    },
    "top": {
        "knit": "a knit sweater",
        "mockneck_knit": "a mock neck knit sweater",
        "hoodie": "a pullover hoodie",
        "sweatshirt": "a crewneck sweatshirt",
        "longsleeve": "a long sleeve t-shirt",
        "crop_longsleeve": "a cropped long sleeve t-shirt",
        "tshirt": "a short sleeve t-shirt",
        "shirt": "a button-up collared shirt",
        "short_shirt": "a short sleeve button-up shirt",
    },
    "bottom": {
        "jeans": "a pair of denim jeans",
        "slacks": "a pair of wide slacks",
        "chino": "a pair of chino pants",
        "fatigue": "a pair of military fatigue pants",
        "cargo": "a pair of cargo pants",
        "sweatpants": "a pair of sweatpants",
        "shorts": "a pair of shorts",
    },
    "shoes": {
        "derby": "a pair of leather derby shoes",
        "sneakers": "a pair of sneakers",
    },
    "accessory": {
        "watch": "a wrist watch",
        "cap": "a baseball cap",
        "bag": "a bag",
        "belt": "a leather belt",
        "muffler": "a scarf",
    },
}

CATEGORY_PROMPTS = {
    "outer": "a photo of an outerwear jacket or coat",
    "top": "a photo of a top, such as a shirt or sweater",
    "bottom": "a photo of pants",
    "shoes": "a photo of shoes",
    "accessory": "a photo of a fashion accessory",
}


@dataclass
class Prediction:
    category: str
    category_score: float
    subcategory: str
    subcategory_score: float


@lru_cache(maxsize=2)
def _load(model_name: str):
    from transformers import CLIPModel, CLIPProcessor

    model = CLIPModel.from_pretrained(model_name)
    processor = CLIPProcessor.from_pretrained(model_name)
    model.eval()
    return model, processor


def _probs(image: Image.Image, prompts: list[str], model_name: str) -> list[float]:
    import torch

    model, processor = _load(model_name)
    inputs = processor(text=prompts, images=image, return_tensors="pt", padding=True)
    with torch.no_grad():
        logits = model(**inputs).logits_per_image[0]
    return logits.softmax(dim=0).tolist()


COLOR_WORDS = {
    "black": "black", "charcoal": "charcoal gray", "gray": "gray", "white": "white",
    "ivory": "ivory", "beige": "beige", "taupe": "taupe", "brown": "brown",
    "khaki": "khaki", "olive": "olive green", "burgundy": "burgundy", "red": "red",
    "navy": "navy blue", "skyblue": "light sky blue", "lightblue_denim": "light wash blue denim",
    "blue_denim": "medium wash blue denim", "indigo_denim": "dark indigo raw denim",
    "green": "green", "yellow": "yellow", "pink": "pink",
}


def classify_color(
    image: Image.Image, garment: str, candidates: list[str] | None = None,
    model_name: str = DEFAULT_MODEL,
) -> list[tuple[str, float]]:
    """Rank palette colors for the garment. Returns [(color, prob), ...]."""
    names = candidates or list(COLOR_WORDS)
    p = _probs(image.convert("RGB"),
               [f"a photo of {COLOR_WORDS[n]} {garment}" for n in names], model_name)
    return sorted(zip(names, p), key=lambda x: -x[1])


def classify(image: Image.Image, model_name: str = DEFAULT_MODEL) -> Prediction:
    """Two steps: pick the category, then the subcategory inside it."""
    image = image.convert("RGB")
    cats = list(CATEGORY_PROMPTS)
    p = _probs(image, [CATEGORY_PROMPTS[c] for c in cats], model_name)
    ci = max(range(len(cats)), key=p.__getitem__)
    category = cats[ci]

    subs = list(LABELS[category])
    q = _probs(image, [f"a photo of {LABELS[category][s]}" for s in subs], model_name)
    si = max(range(len(subs)), key=q.__getitem__)
    return Prediction(category, p[ci], subs[si], q[si])
