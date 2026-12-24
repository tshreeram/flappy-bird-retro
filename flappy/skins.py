"""Bird skins and player-profile persistence for the retro Flappy Bird clone.

Pure data plus JSON helpers: five selectable skins (the free classic plus
four palette swaps bought with coins), the dated top-10 leaderboard, and
load/save/validate for the player profile.  Nothing renders here -
:mod:`flappy.art` consumes the palette resolved by :func:`resolve_palette`.
"""
from __future__ import annotations

import datetime
import json
from pathlib import Path
from typing import Optional

from .art import _BIRD_PALETTE
from .constants import GHOST_MAX_FRAMES

#: Leaderboard size and the date format stored with every score.
MAX_SCORES = 10
DATE_FORMAT = "%Y-%m-%d"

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
            "volume": 1.0, "brightness": 1.0, "scores": [],
            "stats": default_stats(), "ghost": None}


def default_stats() -> dict:
    """Cumulative career counters; ``first_flight`` stays ``None`` until the
    first completed run."""
    return {"pipes": 0, "playtime": 0.0, "near_misses": 0,
            "first_flight": None}


def _valid_date(date: object) -> bool:
    if not isinstance(date, str) or len(date) != 10 \
            or date[4] != "-" or date[7] != "-":
        return False
    try:
        datetime.datetime.strptime(date, DATE_FORMAT)
    except ValueError:
        return False
    return True


def _clean_scores(raw: object) -> list[dict]:
    """Keep well-formed entries of ``raw``, sorted and truncated to 10.

    An entry is well-formed when it is a dict with an ``int`` score >= 0 and
    a ``YYYY-MM-DD`` date; a missing or malformed mode falls back to
    "normal".  Ties keep their saved order (stable sort).
    """
    if not isinstance(raw, list):
        return []
    cleaned: list[dict] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        score = entry.get("score")
        if not isinstance(score, int) or isinstance(score, bool) or score < 0:
            continue
        date = entry.get("date")
        if not _valid_date(date):
            continue
        mode = entry.get("mode")
        cleaned.append({"score": score, "date": date,
                        "mode": mode if isinstance(mode, str) else "normal"})
    cleaned.sort(key=lambda e: -e["score"])
    return cleaned[:MAX_SCORES]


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

    stats = raw.get("stats")
    if isinstance(stats, dict):
        cleaned_stats = default_stats()
        for key in ("pipes", "near_misses"):
            value = stats.get(key)
            if isinstance(value, int) and not isinstance(value, bool) \
                    and value >= 0:
                cleaned_stats[key] = value
        playtime = stats.get("playtime")
        if isinstance(playtime, (int, float)) and not isinstance(playtime, bool) \
                and playtime >= 0:
            cleaned_stats["playtime"] = float(playtime)
        first_flight = stats.get("first_flight")
        if _valid_date(first_flight):
            cleaned_stats["first_flight"] = first_flight
        profile["stats"] = cleaned_stats

    if isinstance(raw.get("scores"), list):
        profile["scores"] = _clean_scores(raw["scores"])
    else:
        # Migration: a pre-leaderboard save carries only "best".  Seed the
        # table from it so old high scores are not lost.
        best = raw.get("best")
        if isinstance(best, int) and not isinstance(best, bool) and best > 0:
            mode = raw.get("mode")
            profile["scores"] = [{
                "score": best,
                "date": datetime.date.today().strftime(DATE_FORMAT),
                "mode": mode if isinstance(mode, str) else "normal",
            }]
    profile["ghost"] = _clean_ghost(raw.get("ghost"))
    return profile


def _clean_ghost(raw: object) -> Optional[dict]:
    """Validate a saved ghost replay, returning None when unusable.

    A ghost is ``{"frames": [y, ...], "flaps": [frame, ...], "score": n,
    "date": "YYYY-MM-DD"}``: one bird altitude per recorded frame plus the
    frames on which the best run flapped.  Anything malformed drops to
    ``None`` - a missing ghost just means no race partner yet.
    """
    if not isinstance(raw, dict):
        return None
    frames = raw.get("frames")
    flaps = raw.get("flaps")
    if not isinstance(frames, list) or not frames \
            or len(frames) > GHOST_MAX_FRAMES:
        return None
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool)
               for v in frames):
        return None
    if not isinstance(flaps, list) or not all(
            isinstance(v, int) and not isinstance(v, bool)
            and 0 <= v < len(frames) for v in flaps):
        return None
    score = raw.get("score")
    date = raw.get("date")
    return {"frames": [float(v) for v in frames], "flaps": list(flaps),
            "score": score if isinstance(score, int)
            and not isinstance(score, bool) and score >= 0 else 0,
            "date": date if _valid_date(date) else ""}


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
