"""Headless tests for skin data and profile persistence (:mod:`flappy.skins`).

Covers the default profile shape, JSON load/save round-trips (including
missing and corrupt files), the dated top-10 leaderboard schema (migration,
clamping, sorting, malformed entries), palette resolution, buying and skin
cycling.  Runs standalone:

    python tests/test_skins.py
"""
from __future__ import annotations

import datetime
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from flappy import art  # noqa: E402
from flappy import skins  # noqa: E402

FAILURES: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    status = "PASS" if cond else "FAIL"
    print(f"  [{status}] {name}" + (f" - {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def temp_path(name: str) -> Path:
    return Path(tempfile.mkdtemp(prefix="flappy_skins_")) / name


def test_skin_data() -> None:
    print("skin data")
    ids = [skin["id"] for skin in skins.SKINS]
    check("five skins in order",
          ids == ["classic", "shadow", "robin", "gold", "mint"],
          f"ids={ids}")
    check("get_skin finds classic", skins.get_skin("classic") is not None)
    check("get_skin unknown returns None", skins.get_skin("nope") is None)


def test_default_profile() -> None:
    print("default profile")
    profile = skins.default_profile()
    check("default coins is 0", profile["coins"] == 0,
          f"coins={profile['coins']}")
    check("default owned is classic", profile["owned"] == ["classic"],
          f"owned={profile['owned']}")
    check("default skin is classic", profile["skin"] == "classic",
          f"skin={profile['skin']}")
    check("default stats zeroed", profile["stats"] == skins.default_stats(),
          f"stats={profile['stats']}")


def test_load_missing_file() -> None:
    print("load: missing file")
    profile = skins.load_profile(temp_path("no_such_profile.json"))
    check("missing file returns defaults",
          profile == skins.default_profile(), f"profile={profile}")


def test_load_corrupt_json() -> None:
    print("load: corrupt json")
    path = temp_path("corrupt.json")
    path.write_text("{ this is not valid json !!")
    profile = skins.load_profile(path)
    check("corrupt json returns defaults",
          profile == skins.default_profile(), f"profile={profile}")


def test_save_load_roundtrip() -> None:
    print("save / load round-trip")
    path = temp_path("profile.json")
    profile = skins.default_profile()
    profile["coins"] = 42
    profile["owned"] = ["classic", "gold"]
    profile["skin"] = "gold"
    skins.save_profile(path, profile)
    loaded = skins.load_profile(path)
    check("coins survive round-trip", loaded["coins"] == 42,
          f"coins={loaded['coins']}")
    check("owned survives round-trip", loaded["owned"] == ["classic", "gold"],
          f"owned={loaded['owned']}")
    check("skin survives round-trip", loaded["skin"] == "gold",
          f"skin={loaded['skin']}")


def test_load_repairs_bad_fields() -> None:
    print("load: field validation")
    path = temp_path("bad_fields.json")
    path.write_text('{"coins": -5, "owned": "not a list", "skin": "mint"}')
    profile = skins.load_profile(path)
    check("negative coins fall back to 0", profile["coins"] == 0,
          f"coins={profile['coins']}")
    check("bad owned falls back to classic", profile["owned"] == ["classic"],
          f"owned={profile['owned']}")
    check("unowned skin selection falls back", profile["skin"] == "classic",
          f"skin={profile['skin']}")


def test_scores_table() -> None:
    print("leaderboard scores")
    today = datetime.date.today().strftime(skins.DATE_FORMAT)

    # A pre-leaderboard save carries only "best"; it migrates into the table.
    legacy = skins.validate_profile({"best": 14, "mode": "chill"})
    check("best-only save migrates into the table",
          legacy["scores"] == [{"score": 14, "date": today, "mode": "chill"}],
          f"scores={legacy['scores']}")

    legacy2 = skins.validate_profile({"best": 3})
    check("migrated entry without mode defaults to normal",
          legacy2["scores"][0]["mode"] == "normal",
          f"scores={legacy2['scores']}")

    check("new profile starts with an empty table",
          skins.default_profile()["scores"] == [])
    check("save without best migrates to empty",
          skins.validate_profile({"coins": 5})["scores"] == [])

    # Malformed entries are dropped; the rest sort descending.
    raw = {"scores": [
        {"score": 5, "date": "2026-01-01", "mode": "normal"},
        {"score": 9, "date": "2026-01-02", "mode": "chill"},
        "not a dict",
        {"score": True, "date": "2026-01-03"},
        {"score": -2, "date": "2026-01-04"},
        {"score": 4.5, "date": "2026-01-05"},
        {"score": 7, "date": "not-a-date"},
        {"score": 7, "date": "2026-13-40"},
        {"score": 1, "date": "2026-01-06"},
        {"score": 8, "date": "2026-01-07"},
        {"score": 6, "date": "2026-01-08", "mode": 42},
        {"score": 2, "date": "2026-01-09"},
        {"score": 3, "date": "2026-01-10"},
    ]}
    cleaned = skins.validate_profile(raw)["scores"]
    check("malformed entries dropped and rest sorted",
          [e["score"] for e in cleaned] == [9, 8, 6, 5, 3, 2, 1],
          f"scores={[e['score'] for e in cleaned]}")
    check("malformed mode falls back to normal",
          next(e for e in cleaned if e["score"] == 6)["mode"] == "normal",
          f"entry={next(e for e in cleaned if e['score'] == 6)}")

    # More than ten valid entries clamp to the top ten.
    many = {"scores": [{"score": i, "date": "2026-02-01"}
                       for i in range(12)]}
    clamped = skins.validate_profile(many)["scores"]
    check("table clamped to ten entries", len(clamped) == 10,
          f"len={len(clamped)}")
    check("clamped keeps the top scores",
          [e["score"] for e in clamped] == list(range(11, 1, -1)),
          f"scores={[e['score'] for e in clamped]}")

    # Equal scores keep their saved order (stable sort).
    tied = {"scores": [{"score": 5, "date": "2026-03-01"},
                       {"score": 5, "date": "2026-03-02"}]}
    check("ties keep saved order",
          [e["date"] for e in skins.validate_profile(tied)["scores"]]
          == ["2026-03-01", "2026-03-02"],
          f"scores={skins.validate_profile(tied)['scores']}")

    # Round-trip through the save file.
    path = temp_path("scores.json")
    profile = skins.default_profile()
    profile["scores"] = [{"score": 4, "date": "2026-05-01", "mode": "insane"}]
    skins.save_profile(path, profile)
    loaded = skins.load_profile(path)
    check("scores survive round-trip", loaded["scores"] == profile["scores"],
          f"scores={loaded['scores']}")


def test_stats_schema() -> None:
    print("career stats schema")
    check("missing stats defaults",
          skins.validate_profile({})["stats"] == skins.default_stats(),
          f"stats={skins.validate_profile({})['stats']}")

    repaired = skins.validate_profile({"stats": {
        "pipes": -3, "playtime": "x", "near_misses": True,
        "first_flight": "2026-99-99"}})
    check("malformed stats repaired to defaults",
          repaired["stats"] == skins.default_stats(), f"stats={repaired['stats']}")

    kept = skins.validate_profile({"stats": {
        "pipes": 4, "playtime": 12.5, "near_misses": 2,
        "first_flight": "2026-06-01"}})
    check("valid stats kept",
          kept["stats"] == {"pipes": 4, "playtime": 12.5, "near_misses": 2,
                            "first_flight": "2026-06-01"},
          f"stats={kept['stats']}")

    path = temp_path("stats.json")
    profile = skins.default_profile()
    profile["stats"] = {"pipes": 9, "playtime": 30.5, "near_misses": 1,
                        "first_flight": "2026-07-04"}
    skins.save_profile(path, profile)
    loaded = skins.load_profile(path)
    check("stats survive round-trip", loaded["stats"] == profile["stats"],
          f"stats={loaded['stats']}")


def test_resolve_palette() -> None:
    print("palette resolution")
    classic = skins.default_profile()
    palette = skins.resolve_palette(classic)
    check("classic palette equals base palette",
          palette == dict(art._BIRD_PALETTE))
    palette["y"] = (0, 0, 0)
    check("resolve returns a copy", art._BIRD_PALETTE["y"] == art.BODY,
          f"y={art._BIRD_PALETTE['y']}")

    shadow = skins.default_profile()
    shadow["owned"].append("shadow")
    shadow["skin"] = "shadow"
    palette = skins.resolve_palette(shadow)
    check("shadow overrides y", palette["y"] == (64, 60, 78),
          f"y={palette['y']}")
    check("shadow keeps untouched keys", palette["k"] == art.PUPIL,
          f"k={palette['k']}")

    unknown = skins.default_profile()
    unknown["skin"] = "nope"
    check("unknown skin falls back to base palette",
          skins.resolve_palette(unknown) == dict(art._BIRD_PALETTE))


def test_buy() -> None:
    print("buying")
    profile = skins.default_profile()
    profile["coins"] = 60
    check("can_afford true when rich enough",
          skins.can_afford(profile, "shadow") is True)
    ok = skins.buy(profile, "shadow")
    check("buy succeeds", ok is True)
    check("coins deducted on buy", profile["coins"] == 35,
          f"coins={profile['coins']}")
    check("skin added to owned", "shadow" in profile["owned"],
          f"owned={profile['owned']}")
    check("skin selected on buy", profile["skin"] == "shadow",
          f"skin={profile['skin']}")

    poor = skins.default_profile()
    poor["coins"] = 10
    before = dict(poor, owned=list(poor["owned"]))
    check("can_afford false when poor",
          skins.can_afford(poor, "robin") is False)
    ok = skins.buy(poor, "robin")
    check("unaffordable buy returns False", ok is False)
    check("unaffordable buy mutates nothing", poor == before,
          f"profile={poor}")

    rich = skins.default_profile()
    rich["coins"] = 1000
    ok = skins.buy(rich, "classic")
    check("already-owned buy returns False", ok is False)
    check("already-owned buy leaves coins", rich["coins"] == 1000,
          f"coins={rich['coins']}")
    check("already-owned buy leaves selection", rich["skin"] == "classic",
          f"skin={rich['skin']}")


def test_cycle_skin() -> None:
    print("skin cycling")
    ids = [skin["id"] for skin in skins.SKINS]
    profile = skins.default_profile()
    profile["coins"] = 77

    nxt = skins.cycle_skin(profile, 1)
    check("cycle forward selects next skin", nxt == ids[1]
          and profile["skin"] == ids[1], f"skin={profile['skin']}")

    profile["skin"] = ids[-1]
    nxt = skins.cycle_skin(profile, 1)
    check("forward wraps from last to first", nxt == ids[0]
          and profile["skin"] == ids[0], f"skin={profile['skin']}")
    nxt = skins.cycle_skin(profile, -1)
    check("backward wraps from first to last", nxt == ids[-1]
          and profile["skin"] == ids[-1], f"skin={profile['skin']}")
    check("cycle always returns a valid id", nxt in ids, f"id={nxt}")
    check("cycle does not change coins", profile["coins"] == 77,
          f"coins={profile['coins']}")
    check("cycle does not change owned", profile["owned"] == ["classic"],
          f"owned={profile['owned']}")


def main() -> int:
    try:
        test_skin_data()
        test_default_profile()
        test_load_missing_file()
        test_load_corrupt_json()
        test_save_load_roundtrip()
        test_load_repairs_bad_fields()
        test_scores_table()
        test_stats_schema()
        test_resolve_palette()
        test_buy()
        test_cycle_skin()
    except Exception as exc:  # noqa: BLE001
        print(f"  [FAIL] unexpected exception: {exc!r}")
        FAILURES.append("unexpected exception")

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S): {', '.join(FAILURES)}")
        return 1
    print("All skin/profile tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
