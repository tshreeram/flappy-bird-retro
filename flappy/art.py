"""Pixel-art asset generation for the retro Flappy Bird clone.

Every sprite is generated at runtime - the game ships with no binary assets:

* The bird is built from ASCII pixel maps (authentic chunky pixel art).
* Pipes, ground, skyline, bushes, clouds and medals are composed from simple
  geometric primitives drawn at the low virtual resolution.
* All text uses a built-in 5x7 bitmap font rendered at integer scales, so it
  looks identical and pixel-crisp on every machine.

Everything is drawn in *virtual* pixels (see :mod:`flappy.constants`).
"""
from __future__ import annotations

import math
import random
from typing import Dict, List, Optional, Tuple

import pygame

from . import constants as C

# --------------------------------------------------------------------------
# Retro palette (NES / PICO-8 inspired)
# --------------------------------------------------------------------------

OUTLINE = (32, 24, 20)
BODY = (255, 222, 62)
WHITE = (245, 246, 248)
PUPIL = (14, 12, 10)
BEAK = (255, 122, 54)
BEAK_DARK = (198, 74, 30)
WING = (250, 160, 40)
WING_DARK = (188, 98, 20)

SKYLINE_BUILDING = (26, 118, 178)
SKYLINE_WINDOW = (96, 186, 226)
BUSH = (24, 122, 46)
BUSH_LIGHT = (46, 168, 66)
GRASS = (44, 168, 64)
GRASS_DARK = (24, 120, 44)
GRASS_LIGHT = (128, 224, 128)
DIRT = (171, 82, 54)
DIRT_DARK = (120, 55, 35)
DIRT_LIGHT = (205, 120, 80)

PIPE = (58, 178, 72)
PIPE_LIGHT = (118, 224, 110)
PIPE_DARK = (24, 104, 40)
PIPE_OUTLINE = (10, 48, 18)

PANEL = (241, 242, 243)
PANEL_BORDER = (12, 10, 10)
PANEL_SHADE = (186, 188, 194)
TEXT_RED = (255, 0, 77)
TEXT_WHITE = (241, 242, 243)
TEXT_BLACK = (12, 10, 10)
TEXT_GRAY = (122, 122, 130)
CLOUD = (241, 242, 243)

COIN = (255, 204, 41)
COIN_RIM = (160, 110, 10)
COIN_SHINE = (255, 244, 180)
POWERUP_SHIELD = (140, 200, 255)

MEDAL_COLORS: Dict[str, Tuple[Tuple[int, int, int], Tuple[int, int, int]]] = {
    "bronze": ((205, 127, 50), (140, 82, 30)),
    "silver": ((192, 192, 192), (118, 118, 126)),
    "gold": ((255, 204, 41), (188, 138, 20)),
    "platinum": ((226, 228, 236), (150, 156, 170)),
}

# --------------------------------------------------------------------------
# Bird sprite: ASCII pixel maps
# --------------------------------------------------------------------------

_BIRD_PALETTE = {
    "o": OUTLINE,
    "y": BODY,
    "w": WHITE,
    "k": PUPIL,
    "b": BEAK,
    "B": BEAK_DARK,
    "g": WING,
    "G": WING_DARK,
}

# 16x12 canvas; the body is a slim oval (max ~11 px wide) with transparent
# margins so the silhouette reads as a bird, not a ball.
_BIRD_BASE = [
    "................",
    ".....oooooo.....",
    "....ooyyyyoo....",
    "...oyywwkyyyo...",
    "...oyywwkyyyo...",
    "...oyyyyyyyybbb",
    "...oyyyyyyyyBBB",
    "...oyywwwwyyyo..",
    "....oyywwwwyyo..",
    ".....ooyyyyo...",
    "......ooooo....",
    "................",
]


def _apply_wing(rows: List[str], r0: int, c0: int, c1: int) -> List[str]:
    """Overlay a two-row wing patch on the base sprite rows."""
    out = [list(r) for r in rows]
    for y in range(r0, r0 + 2):
        for x in range(c0, c1 + 1):
            out[y][x] = "g" if y == r0 else "G"
    return ["".join(r) for r in out]


def _sprite(rows: List[str],
            palette: Optional[Dict[str, Tuple[int, int, int]]] = None
            ) -> pygame.Surface:
    """Build a transparent surface from an ASCII pixel map."""
    pal = _BIRD_PALETTE if palette is None else palette
    surf = pygame.Surface((C.BIRD_W, C.BIRD_H), pygame.SRCALPHA)
    for y, row in enumerate(rows[: C.BIRD_H]):
        for x, ch in enumerate(row.ljust(C.BIRD_W, ".")[: C.BIRD_W]):
            colour = pal.get(ch)
            if colour is not None:
                surf.set_at((x, y), colour)
    return surf


def make_bird_frames(
        palette: Optional[Dict[str, Tuple[int, int, int]]] = None
) -> List[pygame.Surface]:
    """Return the three wing-position frames: ``[mid, up, down]``.

    The game cycles them in the order ``up -> mid -> down -> mid`` for a
    classic flap animation.  ``palette`` overrides the bird colours
    (see :func:`flappy.skins.resolve_palette`); ``None`` keeps classic.
    """
    return [
        _sprite(_apply_wing(_BIRD_BASE, 5, 4, 7), palette),   # mid
        _sprite(_apply_wing(_BIRD_BASE, 2, 3, 5), palette),   # up
        _sprite(_apply_wing(_BIRD_BASE, 7, 4, 7), palette),   # down
    ]


# --------------------------------------------------------------------------
# Environment
# --------------------------------------------------------------------------

def make_stars() -> pygame.Surface:
    """Sparse pixel-star field for the night sky (transparent background)."""
    surf = pygame.Surface((C.VIRT_W, 100), pygame.SRCALPHA)
    rng = random.Random(99)
    for _ in range(28):
        x = rng.randint(2, C.VIRT_W - 3)
        y = rng.randint(2, 96)
        colour = WHITE if rng.random() < 0.8 else (255, 236, 39)
        surf.set_at((x, y), colour)
        if rng.random() < 0.25:          # a few brighter 2px stars
            surf.set_at((x + 1, y), colour)
            surf.set_at((x, y + 1), colour)
    return surf


def make_moon() -> pygame.Surface:
    """Small pixel-art full moon with craters (transparent background)."""
    surf = pygame.Surface((12, 12), pygame.SRCALPHA)
    pygame.draw.circle(surf, WHITE, (6, 6), 5)
    for cx, cy in ((4, 4), (7, 7), (5, 8)):
        pygame.draw.circle(surf, (214, 216, 222), (cx, cy), 1)
    return surf


def make_coin() -> pygame.Surface:
    """Small pixel-art coin with a rim and shine (transparent background)."""
    surf = pygame.Surface((8, 8), pygame.SRCALPHA)
    pygame.draw.circle(surf, COIN_RIM, (4, 4), 4)
    pygame.draw.circle(surf, COIN, (4, 4), 3)
    surf.set_at((3, 3), COIN_SHINE)
    surf.set_at((3, 2), COIN_SHINE)
    return surf


def make_powerup(kind: str) -> pygame.Surface:
    """Small pixel-art pickup icon for one power-up kind (transparent)."""
    surf = pygame.Surface((8, 8), pygame.SRCALPHA)
    if kind == "shield":
        pygame.draw.circle(surf, POWERUP_SHIELD, (4, 4), 3)
        surf.set_at((3, 3), WHITE)               # shine
    elif kind == "slowmo":
        pygame.draw.circle(surf, WHITE, (4, 4), 3, 1)       # clock face
        pygame.draw.line(surf, PUPIL, (4, 4), (4, 2), 1)    # minute hand
        pygame.draw.line(surf, PUPIL, (4, 4), (6, 4), 1)    # hour hand
    else:  # double
        surf.blit(render_text("2", 1, TEXT_RED, None), (2, 1))
    return surf


def make_skyline() -> pygame.Surface:
    """Tileable distant city silhouette strip."""
    surf = pygame.Surface((C.VIRT_W, C.SKYLINE_H), pygame.SRCALPHA)
    rng = random.Random(42)
    x = 0
    while x < C.VIRT_W:
        w = rng.randint(12, 26)
        if x + w > C.VIRT_W:
            w = C.VIRT_W - x
        h = rng.randint(16, C.SKYLINE_H - 6)
        rect = pygame.Rect(x, C.SKYLINE_H - h, w, h)
        pygame.draw.rect(surf, SKYLINE_BUILDING, rect)
        # Window grid.
        for wy in range(rect.top + 3, rect.bottom - 2, 5):
            for wx in range(rect.left + 2, rect.right - 2, 5):
                if rng.random() < 0.6:
                    surf.set_at((wx, wy), SKYLINE_WINDOW)
                    surf.set_at((wx + 1, wy), SKYLINE_WINDOW)
        # Occasionally add a rooftop antenna.
        if rng.random() < 0.3:
            ax = rect.centerx
            pygame.draw.line(surf, SKYLINE_BUILDING, (ax, rect.top),
                             (ax, rect.top - 4), 1)
        x += w
    return surf


def make_bushes() -> pygame.Surface:
    """Tileable row of bushes that sits on the ground line."""
    surf = pygame.Surface((C.BUSH_TILE_W, C.BUSH_H), pygame.SRCALPHA)
    for cx in range(-6, C.BUSH_TILE_W + 12, 12):
        pygame.draw.ellipse(surf, BUSH,
                            pygame.Rect(cx - 9, 2, 18, C.BUSH_H + 12))
        pygame.draw.ellipse(surf, BUSH_LIGHT,
                            pygame.Rect(cx - 6, 4, 8, 5))
    return surf


def make_ground_tile() -> pygame.Surface:
    """Tileable ground strip: diagonal-striped grass over speckled dirt."""
    surf = pygame.Surface((C.GROUND_TILE_W, C.GROUND_H))
    pygame.draw.rect(surf, DIRT, surf.get_rect())

    # Speckles (kept away from the tile edges so tiling stays seamless).
    rng = random.Random(7)
    for _ in range(60):
        x = rng.randint(2, C.GROUND_TILE_W - 4)
        y = rng.randint(11, C.GROUND_H - 3)
        colour = DIRT_DARK if rng.random() < 0.6 else DIRT_LIGHT
        pygame.draw.rect(surf, colour, pygame.Rect(x, y, rng.randint(1, 2), 1))

    # Grass band with diagonal stripes (period 8 divides the tile width).
    grass_rect = pygame.Rect(0, 0, C.GROUND_TILE_W, 8)
    pygame.draw.rect(surf, GRASS, grass_rect)
    for y in range(8):
        for x in range(C.GROUND_TILE_W):
            if (x + y) % 8 < 2:
                surf.set_at((x, y), GRASS_DARK)
    pygame.draw.line(surf, GRASS_LIGHT, (0, 0), (C.GROUND_TILE_W - 1, 0), 1)
    pygame.draw.line(surf, GRASS_DARK, (0, 8), (C.GROUND_TILE_W - 1, 8), 1)
    return surf


def make_cloud(width: int) -> pygame.Surface:
    """A small puffy cloud sprite."""
    h = max(8, width * 2 // 5)
    surf = pygame.Surface((width, h), pygame.SRCALPHA)
    colour = (*CLOUD, 235)
    pygame.draw.ellipse(surf, colour, pygame.Rect(0, h // 3, width // 2, h * 2 // 3))
    pygame.draw.ellipse(surf, colour, pygame.Rect(width // 4, 0, width // 2, h))
    pygame.draw.ellipse(surf, colour, pygame.Rect(width // 2, h // 4, width // 2, h * 3 // 4))
    return surf


# --------------------------------------------------------------------------
# Pipes
# --------------------------------------------------------------------------

def _draw_pipe_body(surf: pygame.Surface, x: int, width: int,
                    top: int, height: int) -> None:
    """Draw the shaded pipe body column."""
    pygame.draw.rect(surf, PIPE, pygame.Rect(x, top, width, height))
    pygame.draw.rect(surf, PIPE_LIGHT, pygame.Rect(x + 4, top, 6, height))
    pygame.draw.rect(surf, PIPE_DARK, pygame.Rect(x + width - 9, top, 5, height))
    pygame.draw.rect(surf, PIPE_OUTLINE, pygame.Rect(x, top, width, height), 1)


def _draw_pipe_cap(surf: pygame.Surface, x: int, width: int, y: int) -> None:
    """Draw the wider cap section at ``y``."""
    h = int(C.PIPE_CAP_H)
    pygame.draw.rect(surf, PIPE, pygame.Rect(x, y, width, h))
    pygame.draw.rect(surf, PIPE_LIGHT, pygame.Rect(x + 4, y + 1, 6, h - 2))
    pygame.draw.rect(surf, PIPE_DARK, pygame.Rect(x + width - 9, y + 1, 5, h - 2))
    pygame.draw.rect(surf, PIPE_OUTLINE, pygame.Rect(x, y, width, h), 1)


def make_pipe_top(gap_top: float) -> pygame.Surface:
    """Pipe hanging from the ceiling; its cap sits at the gap opening."""
    gap_top = int(gap_top)
    cap_w = int(C.PIPE_W) + 2 * int(C.PIPE_CAP_OVER)
    body_x = int(C.PIPE_CAP_OVER)
    surf = pygame.Surface((cap_w, max(gap_top, 1)), pygame.SRCALPHA)
    _draw_pipe_body(surf, body_x, int(C.PIPE_W), 0, gap_top)
    _draw_pipe_cap(surf, 0, cap_w, gap_top - int(C.PIPE_CAP_H))
    return surf


def make_pipe_bottom(gap_bottom: float) -> pygame.Surface:
    """Pipe rising from the ground; its cap sits at the gap opening."""
    gap_bottom = int(gap_bottom)
    height = C.GROUND_Y - gap_bottom
    cap_w = int(C.PIPE_W) + 2 * int(C.PIPE_CAP_OVER)
    body_x = int(C.PIPE_CAP_OVER)
    surf = pygame.Surface((cap_w, max(height, 1)), pygame.SRCALPHA)
    _draw_pipe_body(surf, body_x, int(C.PIPE_W), 0, height)
    _draw_pipe_cap(surf, 0, cap_w, 0)
    return surf


# --------------------------------------------------------------------------
# Medals
# --------------------------------------------------------------------------

def _star_points(cx: float, cy: float, r_outer: float,
                 r_inner: float) -> List[Tuple[float, float]]:
    points = []
    for i in range(10):
        r = r_outer if i % 2 == 0 else r_inner
        angle = -math.pi / 2 + i * math.pi / 5
        points.append((cx + r * math.cos(angle), cy + r * math.sin(angle)))
    return points


def make_medal(kind: str) -> pygame.Surface:
    """A pixel-style award medal with a star emblem."""
    size = 22
    surf = pygame.Surface((size, size), pygame.SRCALPHA)
    base, dark = MEDAL_COLORS.get(kind, MEDAL_COLORS["bronze"])
    pygame.draw.circle(surf, dark, (size // 2, size // 2), size // 2)
    pygame.draw.circle(surf, base, (size // 2, size // 2), size // 2 - 2)
    pygame.draw.polygon(surf, WHITE, _star_points(size / 2, size / 2, 6, 2.6))
    return surf


# --------------------------------------------------------------------------
# Retro pixel text (built-in 5x7 bitmap font)
# --------------------------------------------------------------------------

# Classic 5x7 bitmap font: every glyph is 7 rows of 5 bits, leftmost bit
# first.  Uppercase letters, digits and common punctuation - everything the
# game needs.  Rendering from bitmaps (instead of a system font) gives the
# same crisp, consistent arcade look on every machine and at every size.
_FONT_5X7: Dict[str, Tuple[str, ...]] = {
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    "D": ("11100", "10010", "10001", "10001", "10001", "10010", "11100"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "G": ("01110", "10001", "10000", "10111", "10001", "10001", "01110"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("11111", "00100", "00100", "00100", "00100", "00100", "11111"),
    "J": ("00111", "00010", "00010", "00010", "00010", "10010", "01100"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "Q": ("01110", "10001", "10001", "10001", "10101", "10010", "01101"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    "W": ("10001", "10001", "10001", "10101", "10101", "11011", "10001"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00110", "01000", "10000", "11111"),
    "3": ("11111", "00010", "00100", "00010", "00001", "10001", "01110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("00110", "01000", "10000", "11110", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00010", "01100"),
    " ": ("00000",) * 7,
    "!": ("00100", "00100", "00100", "00100", "00100", "00000", "00100"),
    "?": ("01110", "10001", "00001", "00110", "00100", "00000", "00100"),
    "-": ("00000", "00000", "00000", "01110", "00000", "00000", "00000"),
    ".": ("00000", "00000", "00000", "00000", "00000", "00110", "00110"),
    ",": ("00000", "00000", "00000", "00000", "00110", "00110", "01100"),
    ":": ("00000", "00100", "00100", "00000", "00100", "00100", "00000"),
    "/": ("00001", "00010", "00010", "00100", "01000", "01000", "10000"),
    "'": ("00100", "00100", "00000", "00000", "00000", "00000", "00000"),
    "+": ("00000", "00100", "00100", "11111", "00100", "00100", "00000"),
    "%": ("11001", "11010", "00100", "01000", "10000", "00011", "00011"),
    "#": ("01010", "01010", "11111", "01010", "11111", "01010", "01010"),
    "(": ("00010", "00100", "01000", "01000", "01000", "00100", "00010"),
    ")": ("01000", "00100", "00010", "00010", "00010", "00100", "01000"),
}

_GLYPH_W = 5
_GLYPH_H = 7
_GLYPH_GAP = 1
_text_cache: Dict[tuple, pygame.Surface] = {}


def _draw_glyphs(target: pygame.Surface, text: str,
                 colour: Tuple[int, int, int], dx: int, dy: int) -> None:
    """Stamp every glyph of ``text`` onto ``target`` at a pixel offset."""
    for i, ch in enumerate(text.upper()):
        rows = _FONT_5X7.get(ch)
        if rows is None:
            continue  # unknown character -> blank
        x0 = i * (_GLYPH_W + _GLYPH_GAP) + dx
        for ry, row in enumerate(rows):
            for rx, bit in enumerate(row):
                if bit == "1":
                    target.set_at((x0 + rx, ry + dy), colour)


def render_text(text: str, scale: int = 1,
                colour: Tuple[int, int, int] = TEXT_WHITE,
                outline: Optional[Tuple[int, int, int]] = None,
                outline_w: int = 1) -> pygame.Surface:
    """Render text with the built-in 5x7 pixel font at an integer scale.

    Each font pixel becomes a ``scale x scale`` block of solid colour, so the
    result is always crisp and identical on every machine.  Results are
    cached per (text, scale, colour, outline).
    """
    key = (text, scale, colour, outline, outline_w)
    cached = _text_cache.get(key)
    if cached is not None:
        return cached

    scale = max(1, int(scale))
    pad = outline_w if outline is not None else 0
    n = max(len(text.upper()), 1)
    w1 = n * (_GLYPH_W + _GLYPH_GAP) - _GLYPH_GAP
    surf = pygame.Surface((w1 + 2 * pad, _GLYPH_H + 2 * pad), pygame.SRCALPHA)

    if outline is not None:
        for dx in range(-outline_w, outline_w + 1):
            for dy in range(-outline_w, outline_w + 1):
                if dx or dy:
                    _draw_glyphs(surf, text, outline, pad + dx, pad + dy)
    _draw_glyphs(surf, text, colour, pad, pad)

    if scale > 1:
        surf = pygame.transform.scale(surf, (surf.get_width() * scale,
                                             surf.get_height() * scale))

    _text_cache[key] = surf
    return surf


def draw_text(surface: pygame.Surface, text: str, scale: int, centre,
              colour: Tuple[int, int, int],
              outline: Optional[Tuple[int, int, int]] = None,
              outline_w: int = 1) -> None:
    """Blit :func:`render_text` centred on ``centre``."""
    img = render_text(text, scale, colour, outline, outline_w)
    surface.blit(img, img.get_rect(center=(int(centre[0]), int(centre[1]))))