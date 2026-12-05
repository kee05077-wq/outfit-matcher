"""Color palette and dominant-color extraction with OpenCV.

Each wardrobe item has one color name from PALETTE. A color is either
neutral (black, white, gray ... do not count as a "color" in an outfit)
or chromatic (navy, brown, olive ...).
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class Color:
    name: str
    rgb: tuple[int, int, int]
    chromatic: bool
    korean: str


PALETTE: dict[str, Color] = {
    c.name: c
    for c in [
        Color("black", (25, 25, 25), False, "블랙"),
        Color("charcoal", (64, 64, 66), False, "차콜"),
        Color("gray", (128, 128, 130), False, "그레이"),
        Color("white", (240, 240, 238), False, "화이트"),
        Color("silver", (192, 192, 196), False, "실버"),
        Color("ivory", (236, 228, 208), True, "아이보리"),
        Color("beige", (205, 186, 150), True, "베이지"),
        Color("taupe", (140, 124, 106), True, "토프"),
        Color("brown", (110, 72, 45), True, "브라운"),
        Color("khaki", (150, 140, 95), True, "카키"),
        Color("olive", (95, 98, 55), True, "올리브"),
        Color("burgundy", (110, 30, 45), True, "버건디"),
        Color("red", (190, 40, 40), True, "레드"),
        Color("navy", (30, 38, 70), True, "네이비"),
        Color("skyblue", (150, 190, 225), True, "하늘색"),
        Color("lightblue_denim", (150, 175, 205), True, "연청"),
        Color("blue_denim", (95, 125, 170), True, "중청"),
        Color("indigo_denim", (45, 58, 90), True, "진청"),
        Color("green", (50, 120, 70), True, "그린"),
        Color("yellow", (225, 200, 70), True, "옐로"),
        Color("pink", (230, 170, 180), True, "핑크"),
    ]
}

# Colors that look alike are treated as the same color when counting
# how many colors an outfit uses (e.g. a navy coat with indigo jeans).
COLOR_GROUP = {
    "navy": "blue",
    "indigo_denim": "blue",
    "blue_denim": "blue",
    "lightblue_denim": "blue",
    "skyblue": "blue",
    "ivory": "beige",
    "beige": "beige",
    "taupe": "brown",
    "brown": "brown",
    "khaki": "olive",
    "olive": "olive",
}


def is_chromatic(name: str) -> bool:
    return PALETTE[name].chromatic


def color_group(name: str) -> str:
    return COLOR_GROUP.get(name, name)


def _rgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """rgb: (N, 3) uint8 -> (N, 3) float32 CIELAB."""
    pixels = rgb.reshape(-1, 1, 3).astype(np.uint8)
    lab = cv2.cvtColor(pixels, cv2.COLOR_RGB2LAB).reshape(-1, 3).astype(np.float32)
    # OpenCV scales L to 0..255 and a, b with +128 offset.
    lab[:, 0] *= 100.0 / 255.0
    lab[:, 1:] -= 128.0
    return lab


_PALETTE_NAMES = list(PALETTE)
_PALETTE_LAB = _rgb_to_lab(np.array([PALETTE[n].rgb for n in _PALETTE_NAMES]))


def nearest_color(rgb: tuple[int, int, int] | np.ndarray) -> str:
    """Name of the palette color closest to rgb in CIELAB space."""
    lab = _rgb_to_lab(np.asarray(rgb, dtype=np.uint8).reshape(1, 3))[0]
    dist = np.linalg.norm(_PALETTE_LAB - lab, axis=1)
    return _PALETTE_NAMES[int(np.argmin(dist))]


def foreground_mask(image_bgr: np.ndarray, iterations: int = 4) -> np.ndarray:
    """Rough garment mask with GrabCut, assuming the item is near the center.

    Returns a uint8 mask (1 = garment). Falls back to a center crop if
    GrabCut finds almost nothing.
    """
    h, w = image_bgr.shape[:2]
    rect = (int(w * 0.1), int(h * 0.1), int(w * 0.8), int(h * 0.8))
    mask = np.zeros((h, w), np.uint8)
    bgd = np.zeros((1, 65), np.float64)
    fgd = np.zeros((1, 65), np.float64)
    try:
        cv2.grabCut(image_bgr, mask, rect, bgd, fgd, iterations, cv2.GC_INIT_WITH_RECT)
        fg = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 1, 0).astype(np.uint8)
    except cv2.error:
        fg = np.zeros((h, w), np.uint8)
    if fg.sum() < 0.05 * h * w:
        fg = np.zeros((h, w), np.uint8)
        fg[int(h * 0.25) : int(h * 0.75), int(w * 0.25) : int(w * 0.75)] = 1
    return fg


def dominant_colors(
    image_bgr: np.ndarray, k: int = 3, use_mask: bool = True, max_side: int = 256
) -> list[tuple[tuple[int, int, int], float]]:
    """K-means on garment pixels. Returns [(rgb, share), ...] largest first."""
    h, w = image_bgr.shape[:2]
    scale = max_side / max(h, w)
    if scale < 1:
        image_bgr = cv2.resize(image_bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)

    if use_mask:
        mask = foreground_mask(image_bgr)
        pixels = image_bgr[mask == 1]
    else:
        pixels = image_bgr.reshape(-1, 3)

    pixels = cv2.cvtColor(pixels.reshape(-1, 1, 3), cv2.COLOR_BGR2RGB).reshape(-1, 3)
    data = pixels.astype(np.float32)
    k = max(1, min(k, len(data)))
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
    _, labels, centers = cv2.kmeans(data, k, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(labels.ravel(), minlength=k)
    order = np.argsort(-counts)
    total = counts.sum()
    return [
        (tuple(int(v) for v in centers[i]), float(counts[i] / total))
        for i in order
    ]


def read_image(path) -> np.ndarray | None:
    """cv2.imread that also works with non-ASCII (e.g. Korean) paths on Windows."""
    try:
        data = np.fromfile(str(path), dtype=np.uint8)
    except OSError:
        return None
    if data.size == 0:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def main_color(image_bgr: np.ndarray) -> str:
    """Palette name of the largest color cluster in the garment."""
    rgb, _ = dominant_colors(image_bgr)[0]
    return nearest_color(rgb)
