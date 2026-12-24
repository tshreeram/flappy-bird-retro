"""Headless tests for power-ups (ROADMAP item 8).

Covers spawn rarity (power-ups rarer than coins, one rng roll per spawn),
the single active slot (a new pickup replaces the current one), the three
power-up effects - shield saves exactly one hit then the next kills,
slow-mo scales bird and pipe motion, double doubles score gains while
career stats count real pipes - expiry, the HUD line, and that the save
schema is unchanged.  Deterministic: every run drives the real Game with
fixed timesteps.  Runs standalone:

    python tests/test_powerups.py
"""
from __future__ import annotations

import json
import os
import random
import sys
import tempfile
from pathlib import Path
from typing import Tuple

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from flappy import art  # noqa: E402
from flappy import constants as C  # noqa: E402
from flappy.entities import PipeManager, PipePair, PowerUp  # noqa: E402
from flappy.game import Game, State  # noqa: E402

FAILURES: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    status = "PASS" if cond else "FAIL"
    print(f"  [{status}] {name}" + (f" - {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def make_game() -> Game:
    """Create a game with best-score persistence pointed at a temp file."""
    tmp = Path(tempfile.mkdtemp(prefix="flappy_powerup_"))
    C.BEST_SCORE_FILE = tmp / "best_score.json"
    return Game()


def start_playing(g: Game) -> None:
    g.action()            # MENU -> READY
    g.action()            # READY -> PLAYING


def isolate_pipes(g: Game) -> None:
    """Keep spawned pipes far from the bird so only ground matters."""
    g.pipes.pairs = []
    g.pipes._spawn_x = lambda: 400.0


def test_spawn_rates() -> None:
    print("spawn rates: power-ups rarer than coins")
    m = PipeManager()
    m.rng = random.Random(1234)
    for _ in range(400):
        m.pairs = []          # force the spawn branch every iteration
        m.update(0.0, 0)
    check("power-ups spawned", m.powerups_spawned > 0,
          f"n={m.powerups_spawned}")
    check("power-ups rarer than coins",
          m.powerups_spawned < m.coins_spawned,
          f"powerups={m.powerups_spawned} coins={m.coins_spawned}")
    check("coin rate preserved by the shared roll",
          abs(m.coins_spawned / 400 - C.COIN_CHANCE) < 0.05,
          f"rate={m.coins_spawned / 400:.3f}")


def test_pickup_replaces_active_slot() -> None:
    print("one active slot; a new pickup replaces it")
    g = make_game()
    start_playing(g)
    isolate_pipes(g)
    shield = PowerUp(g.bird.x, g.bird.y, "shield")
    g.pipes.powerups.append(shield)
    g.update(C.PHYSICS_STEP)
    check("pickup activates the shield",
          g.powerup is not None and g.powerup[0] == "shield",
          f"powerup={g.powerup}")
    check("expiry set from POWERUP_TIMES",
          g.powerup is not None
          and abs(g.powerup[1] - (g.time + C.POWERUP_TIMES["shield"])) < 1e-9,
          f"powerup={g.powerup}")
    double = PowerUp(g.bird.x, g.bird.y, "double")
    g.pipes.powerups.append(double)
    g.update(C.PHYSICS_STEP)
    check("new pickup replaces the active one", g.powerup[0] == "double",
          f"powerup={g.powerup}")
    # Assert on the two added pickups by reference: the forced-empty
    # pairs list also spawns background pickups at x=400 that the
    # unseeded roll may leave uncollected.
    check("collected pickups are consumed",
          shield.collected and double.collected,
          f"shield={shield.collected} double={double.collected}")


def test_shield_survives_one_hit() -> None:
    print("shield: one saved hit, then the next kills")
    g = make_game()
    start_playing(g)
    isolate_pipes(g)
    g.powerup = ("shield", g.time + C.POWERUP_TIMES["shield"])

    g.bird.y = C.GROUND_Y - C.BIRD_HITBOX_R - 0.5
    g.bird.vy = 200.0
    g.update(C.PHYSICS_STEP)
    check("shielded ground hit survives", g.state is State.PLAYING,
          f"state={g.state.name}")
    check("shield consumed on impact", g.powerup is None,
          f"powerup={g.powerup}")
    check("shielded hit bounces the bird", g.bird.vy < 0, f"vy={g.bird.vy}")
    check("invulnerability window opened", g.time < g.invuln_until,
          f"invuln_until={g.invuln_until}")

    for _ in range(120):                 # ride out the grace window
        g.update(C.PHYSICS_STEP)
    check("alive through the invulnerability window",
          g.state is State.PLAYING, f"state={g.state.name}")

    isolate_pipes(g)
    g.bird.y = C.GROUND_Y - C.BIRD_HITBOX_R - 0.5
    g.bird.vy = 200.0
    g.update(C.PHYSICS_STEP)
    check("second hit kills once the shield is gone",
          g.state is State.DYING, f"state={g.state.name}")


def test_slowmo_scales_time() -> None:
    print("slow-mo scales bird and pipe motion")

    def measure(kind) -> Tuple[float, float]:
        g = make_game()
        start_playing(g)
        isolate_pipes(g)
        if kind is not None:
            g.powerup = (kind, g.time + C.POWERUP_TIMES[kind])
        g.bird.y = 100.0
        g.bird.vy = 0.0
        pair = PipePair(300.0, 110.0)
        g.pipes.pairs = [pair]
        for _ in range(40):
            g.update(C.PHYSICS_STEP)
        return g.bird.vy, 300.0 - pair.x

    vy_normal, dx_normal = measure(None)
    vy_slow, dx_slow = measure("slowmo")

    check("slow-mo halves bird acceleration",
          abs(vy_slow / vy_normal - C.SLOWMO_SCALE) < 0.01,
          f"ratio={vy_slow / vy_normal:.3f}")
    check("slow-mo halves pipe scroll",
          abs(dx_slow / dx_normal - C.SLOWMO_SCALE) < 0.01,
          f"ratio={dx_slow / dx_normal:.3f}")

    # Expiry returns the world to normal speed.  The bird hovers so it
    # stays alive for the whole window (death would stop _update_playing).
    g = make_game()
    start_playing(g)
    isolate_pipes(g)
    g.powerup = ("slowmo", g.time + C.POWERUP_TIMES["slowmo"])
    for _ in range(int(C.POWERUP_TIMES["slowmo"] * 120) + 10):
        g.bird.y = 100.0
        g.bird.vy = 0.0
        g.update(C.PHYSICS_STEP)
    check("slow-mo expires", g.powerup is None, f"powerup={g.powerup}")


def test_double_doubles_score() -> None:
    print("double: doubled gains, real pipes in stats")
    g = make_game()
    start_playing(g)
    isolate_pipes(g)
    g.powerup = ("double", g.time + C.POWERUP_TIMES["double"])
    g.pipes.pairs = [PipePair(C.BIRD_X - 8.0, g.bird.y)]
    g.update(C.PHYSICS_STEP)
    check("double doubles a pipe point", g.score == 2, f"score={g.score}")
    check("career stats count real pipes",
          g.profile["stats"]["pipes"] == 1,
          f"pipes={g.profile['stats']['pipes']}")

    g.powerup = ("double", g.time - 0.1)     # expired slot
    g.pipes.pairs = [PipePair(C.BIRD_X - 8.0, g.bird.y)]
    g.update(C.PHYSICS_STEP)
    check("expired double scores normally", g.score == 3, f"score={g.score}")


def test_powerup_hud_renders() -> None:
    print("HUD shows the active power-up and remaining time")
    g = make_game()
    start_playing(g)
    isolate_pipes(g)

    def band_pixels() -> int:
        return sum(1 for x in range(C.VIRT_W) for y in range(32, 46)
                   if g.canvas.get_at((x, y))[:3] == art.TEXT_WHITE)

    g.draw()
    before = band_pixels()
    g.powerup = ("shield", g.time + 10.0)
    g.draw()
    after = band_pixels()
    check("HUD line appears with an active power-up", after > before + 10,
          f"before={before} after={after}")


def test_save_schema_unchanged() -> None:
    print("save schema unchanged by power-ups")
    g = make_game()
    start_playing(g)
    isolate_pipes(g)
    g.pipes.powerups.append(PowerUp(g.bird.x, g.bird.y, "slowmo"))
    g.update(C.PHYSICS_STEP)
    check("slowmo collected",
          g.powerup is not None and g.powerup[0] == "slowmo",
          f"powerup={g.powerup}")

    g.bird.y = C.GROUND_Y - C.BIRD_HITBOX_R - 0.5
    g.bird.vy = 300.0
    g.update(C.PHYSICS_STEP)
    check("slowmo does not save from the ground", g.state is State.DYING,
          f"state={g.state.name}")

    saved = json.loads(Path(C.BEST_SCORE_FILE).read_text())
    check("save keys unchanged",
          set(saved) == {"best", "mode", "scores", "stats",
                         "coins", "owned", "skin", "volume", "brightness",
                         "ghost"},
          f"keys={sorted(saved)}")
    check("power-up state not persisted", "powerup" not in saved)
    g2 = Game()      # validate_profile runs while loading the same file
    check("profile reloads cleanly", g2.profile["coins"] == saved["coins"])


def main() -> int:
    pygame.display.init()
    try:
        test_spawn_rates()
        test_pickup_replaces_active_slot()
        test_shield_survives_one_hit()
        test_slowmo_scales_time()
        test_double_doubles_score()
        test_powerup_hud_renders()
        test_save_schema_unchanged()
    finally:
        pygame.quit()

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S): {', '.join(FAILURES)}")
        return 1
    print("All power-up tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())