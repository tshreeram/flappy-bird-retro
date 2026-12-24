"""Bird skins and player-profile persistence for the retro Flappy Bird clone.

Pure data plus JSON helpers: five selectable skins (the free classic plus
four palette swaps bought with coins) and load/save/validate for the player
profile.  Nothing renders here - :mod:`flappy.art` consumes the palette
resolved by :func:`resolve_palette`.
"""
from __future__ import annotations

import json
from pathlib import Path

from .art import _BIRD_PALETTE

#: Every skin in selection order.  ``palette`` overrides keys of
#: :data:`flappy.art._BIRD_PALETTE`; an empty dict keeps the classic look.
SKINS: tuple[dict, ...] = (
    {"id": "classic", "name": "CLASSIC", "cost": 0, "palette": {}},
    {"id": "shadow", "name": "SHADOW", "cost": 25,
     "palette": {"o": (20, 18, 24), "y": (64, 60, 78),
                 "w": (150, 148, 160), "g": (90, 86, 110),
                 "G": (52, 50, 66)}},
    {"id": "robin", "name": "ROBIN", "cost": 50,
     "palette": {"y": (222, 74, 60), "w": (250, 240, 230),
                 "g": (180, 50, 40), "G": (120, 30, 24)}},
    {"id": "gold", "name": "GOLD", "cost": 100,
     "palette": {"y": (255, 204, 41), "w": (255, 244, 180),
                 "g": (230, 170, 20), "G": (160, 110, 10)}},
    {"id": "mint", "name": "MINT", "cost": 150,
     "palette": {"y": (120, 230, 160), "w": (235, 255, 240),
                 "g": (60, 180, 120), "G": (30, 120, 80)}},
)


def get_skin(skin_id: str) -> dict | None:
    """Return the skin dict for ``skin_id``, or ``None`` if unknown."""
    for skin in SKINS:
        if skin["id"] == skin_id:
            return skin
    return None


def default_profile() -> dict:
    """A fresh profile for a new player."""
    return {"coins": 0, "owned": ["classic"], "skin": "classic",
            "volume": 1.0, "brightness": 1.0}


def validate_profile(raw: object) -> dict:
    """Validate a raw JSON object into a profile, repairing bad fields."""
    if not isinstance(raw, dict):
        return default_profile()

    profile = default_profile()
    coins = raw.get("coins")
    if isinstance(coins, int) and not isinstance(coins, bool) and coins >= 0:
        profile["coins"] = coins

    owned = raw.get("owned")
    if isinstance(owned, list):
        known = {skin["id"] for skin in SKINS}
        cleaned: list[str] = []
        for item in owned:
            if isinstance(item, str) and item in known and item not in cleaned:
                cleaned.append(item)
        if "classic" not in cleaned:
            cleaned.insert(0, "classic")
        profile["owned"] = cleaned

    skin = raw.get("skin")
    if isinstance(skin, str) and skin in profile["owned"]:
        profile["skin"] = skin

    volume = raw.get("volume")
    if isinstance(volume, (int, float)) and not isinstance(volume, bool):
        profile["volume"] = min(1.0, max(0.0, float(volume)))
    brightness = raw.get("brightness")
    if isinstance(brightness, (int, float)) and not isinstance(brightness, bool):
        profile["brightness"] = min(1.5, max(0.5, float(brightness)))
    return profile


def load_profile(path: Path | str) -> dict:
    """Read a saved profile, repairing any invalid field to defaults."""
    try:
        raw = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return default_profile()
    return validate_profile(raw)


def save_profile(path: Path | str, profile: dict) -> None:
    """Write the profile as JSON; write failures are ignored."""
    try:
        Path(path).write_text(json.dumps(profile))
    except (OSError, ValueError, TypeError):
        pass


def resolve_palette(profile: dict) -> dict:
    """Copy of the bird palette with the selected skin's overrides applied."""
    palette = dict(_BIRD_PALETTE)
    skin_id = profile.get("skin") if isinstance(profile, dict) else None
    skin = get_skin(skin_id) if isinstance(skin_id, str) else None
    if skin is not None:
        palette.update(skin["palette"])
    return palette


def can_afford(profile: dict, skin_id: str) -> bool:
    """True if the profile holds enough coins for ``skin_id``."""
    skin = get_skin(skin_id)
    if skin is None:
        return False
    coins = profile.get("coins", 0)
    return isinstance(coins, int) and not isinstance(coins, bool) \
        and coins >= skin["cost"]


def buy(profile: dict, skin_id: str) -> bool:
    """Buy ``skin_id`` when affordable and not yet owned; select it."""
    skin = get_skin(skin_id)
    if skin is None or skin_id in profile.get("owned", []):
        return False
    if not can_afford(profile, skin_id):
        return False
    profile["coins"] -= skin["cost"]
    profile.setdefault("owned", []).append(skin_id)
    profile["skin"] = skin_id
    return True


def cycle_skin(profile: dict, direction: int) -> str:
    """Move the selection through :data:`SKINS`, wrapping both ways.

    Pure selection change - it never buys.  The game layer decides whether
    an unaffordable selection should be auto-purchased.
    """
    ids = [skin["id"] for skin in SKINS]
    try:
        idx = ids.index(profile.get("skin", "classic"))
    except ValueError:
        idx = 0
    idx = (idx + direction) % len(ids)
    profile["skin"] = ids[idx]
    return ids[idx]
