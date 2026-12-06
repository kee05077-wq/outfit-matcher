import numpy as np

from outfit_matcher.colors import PALETTE, color_group, dominant_colors, is_chromatic, nearest_color


def test_palette_colors_map_to_themselves():
    for name, c in PALETTE.items():
        assert nearest_color(c.rgb) == name


def test_neutral_vs_chromatic():
    assert not is_chromatic("black")
    assert not is_chromatic("gray")
    assert is_chromatic("navy")
    assert is_chromatic("olive")


def test_similar_blues_share_a_group():
    assert color_group("navy") == color_group("indigo_denim") == "blue"
    assert color_group("black") == "black"


def test_dominant_color_of_solid_garment_on_white_background():
    img = np.full((200, 200, 3), 255, np.uint8)  # white background (BGR)
    img[40:160, 50:150] = (40, 40, 110)  # burgundy-ish square in BGR
    (rgb, share), *_ = dominant_colors(img, k=2)
    assert share > 0.5
    assert nearest_color(rgb) == "burgundy"
