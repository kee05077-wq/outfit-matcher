"""Photo -> wardrobe row: combine OpenCV color clusters with CLIP.

OpenCV alone is fooled by lighting (navy looks black, olive looks taupe).
CLIP alone is fooled by background and models in the photo.
Multiplying the two scores keeps colors both methods agree on.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image

from .classifier import COLOR_WORDS, DEFAULT_MODEL, LABELS, Prediction, classify, classify_color
from .colors import PALETTE, _rgb_to_lab, dominant_colors

DENIM = {"lightblue_denim", "blue_denim", "indigo_denim"}


@dataclass
class Analysis:
    prediction: Prediction
    color: str
    color_scores: list[tuple[str, float]]
    clusters: list[tuple[tuple[int, int, int], float]]

    def csv_row(self, item_id: str = "NEW") -> str:
        p = self.prediction
        return f"{item_id},{p.category},{p.subcategory},,,{self.color},"


def _garment_phrase(category: str, subcategory: str) -> str:
    text = LABELS[category][subcategory]
    for prefix in ("a pair of ", "a "):
        if text.startswith(prefix):
            return text[len(prefix):]
    return text


def color_candidates(category: str, subcategory: str) -> list[str]:
    if subcategory == "jeans":
        return sorted(DENIM | {"black", "gray", "white"})
    return [c for c in COLOR_WORDS if c not in DENIM]


def opencv_color_scores(
    clusters: list[tuple[tuple[int, int, int], float]], candidates: list[str], temperature: float = 10.0
) -> dict[str, float]:
    """Soft vote: each cluster spreads its pixel share over nearby palette colors."""
    lab_pal = _rgb_to_lab(np.array([PALETTE[c].rgb for c in candidates]))
    scores = np.zeros(len(candidates))
    for rgb, share in clusters:
        lab = _rgb_to_lab(np.array(rgb, dtype=np.uint8).reshape(1, 3))[0]
        dist = np.linalg.norm(lab_pal - lab, axis=1)
        w = np.exp(-dist / temperature)
        scores += share * w / w.sum()
    return dict(zip(candidates, scores.tolist()))


def analyze(path_or_image, image_bgr: np.ndarray, model_name: str = DEFAULT_MODEL) -> Analysis:
    pil = path_or_image if isinstance(path_or_image, Image.Image) else Image.open(path_or_image)
    pred = classify(pil, model_name)
    cands = color_candidates(pred.category, pred.subcategory)
    clip = dict(classify_color(pil, _garment_phrase(pred.category, pred.subcategory), cands, model_name))
    clusters = dominant_colors(image_bgr)
    cv = opencv_color_scores(clusters, cands)
    combined = {c: clip[c] * cv[c] for c in cands}
    total = sum(combined.values()) or 1.0
    ranked = sorted(((c, v / total) for c, v in combined.items()), key=lambda x: -x[1])
    return Analysis(pred, ranked[0][0], ranked, clusters)
