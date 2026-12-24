"""Headless tests for the particle system (:mod:`flappy.particles`) and
the Game-level death frame (:mod:`flappy.game`).

Exercises spawning, expiry, the particle cap, pixel-level drawing on a
non-alpha surface, the three burst presets, clearing, and that the sky
pixel is not washed white in the frames after a death.  Runs standalone
with the SDL dummy video/audio drivers:

    python tests/test_juice.py
"""
from __future__ import annotations

import os
import random
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from flappy import constants as C  # noqa: E402
from flappy.game import Game, State  # noqa: E402
from flappy.particles import MAX_PARTICLES, ParticleSystem  # noqa: E402

FAILURES: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    status = "PASS" if cond else "FAIL"
    print(f"  [{status}] {name}" + (f" - {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def test_spawn_and_expire() -> None:
    print("spawn / update / expiry")
    ps = ParticleSystem()
    ps.spawn(72.0, 128.0, 5, [(255, 0, 0)])
    check("spawn fills the system", ps.count == 5, f"count={ps.count}")
    ps.update(0.1)
    check("short update keeps particles alive", ps.count == 5,
          f"count={ps.count}")
    ps.update(10.0)
    check("large dt expires everything", ps.count == 0, f"count={ps.count}")


def test_cap() -> None:
    print("particle cap")
    ps = ParticleSystem()
    ps.spawn(72.0, 128.0, 400, [(10, 20, 30)])
    check("cap enforced", 0 < ps.count <= MAX_PARTICLES,
          f"count={ps.count} cap={MAX_PARTICLES}")


def test_draw() -> None:
    print("draw on a non-alpha surface")
    surface = pygame.Surface((144, 256))
    surface.fill((1, 2, 3))
    ps = ParticleSystem()
    ps.spawn(72.0, 128.0, 10, [(255, 0, 0)])
    ps.update(0.05)  # scatter the particles slightly so pixels are distinct
    raised = ""
    try:
        ps.draw(surface)
    except Exception as exc:  # noqa: BLE001
        raised = repr(exc)
    check("draw does not raise", not raised, raised)
    hit = any(surface.get_at((x, y))[:3] == (255, 0, 0)
              for x in range(62, 83) for y in range(118, 139))
    check("draw paints particle pixels", hit)


def test_bursts() -> None:
    print("burst presets")
    ps = ParticleSystem()
    ps.burst_feathers(72.0, 128.0)
    check("burst_feathers spawns particles", ps.count > 0,
          f"count={ps.count}")
    ps.clear()
    ps.burst_sparkle(72.0, 128.0)
    check("burst_sparkle spawns particles", ps.count > 0,
          f"count={ps.count}")
    ps.clear()
    ps.burst_puff(72.0, 128.0)
    check("burst_puff spawns particles", ps.count > 0, f"count={ps.count}")


def test_clear() -> None:
    print("clear")
    ps = ParticleSystem()
    ps.spawn(72.0, 128.0, 20, [(1, 2, 3)])
    ps.clear()
    check("clear empties the system", ps.count == 0, f"count={ps.count}")


def test_death_no_white_flash() -> None:
    print("death frame keeps the sky (no white flash)")
    tmp = Path(tempfile.mkdtemp(prefix="flappy_juice_"))
    old_best = C.BEST_SCORE_FILE
    C.BEST_SCORE_FILE = tmp / "best_score.json"
    try:
        g = Game()
        g.pipes.rng = random.Random(1234)
        g.action()            # MENU -> READY
        g.action()            # READY -> PLAYING
        g.bird.y = C.GROUND_Y - C.BIRD_HITBOX_R - 0.5
        g.bird.vy = 200.0
        g.update(C.PHYSICS_STEP)      # ground hit -> DYING
        check("ground hit kills the bird", g.state is State.DYING,
              f"state={g.state.name}")
        for _ in range(24):           # 0.2 s after the death frame
            g.update(C.PHYSICS_STEP)
        g.draw()
        expected_sky = C.PHASE_SKY[
            C.DAY_NIGHT_PHASES[g.sky_cycle.start_offset]]
        pixel = tuple(g.canvas.get_at((5, 5))[:3])
        check("sky pixel not washed white after death",
              pixel == expected_sky,
              f"pixel={pixel} sky={expected_sky}")
    finally:
        C.BEST_SCORE_FILE = old_best


def main() -> int:
    pygame.display.init()
    try:
        test_spawn_and_expire()
        test_cap()
        test_draw()
        test_bursts()
        test_clear()
        test_death_no_white_flash()
    finally:
        pygame.quit()

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S): {', '.join(FAILURES)}")
        return 1
    print("All particle tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
