"""Headless tests for oscillating pipe pairs (ROADMAP item 9).

Covers the score threshold (pairs drift only from OSCILLATE_SCORE on),
determinism of the seeded phase, the fairness clamp (gap on-screen and
reachable), the drift rate bound, pixel-level rendering at both oscillation
extremes, ground covering the bottom-pipe overflow, and a real Game run in
which a bird tracking the live gap passes an oscillating pair.
Deterministic: fixed timesteps and seeded managers.  Runs standalone:

    python tests/test_oscillate.py
"""
from __future__ import annotations

import math
import os
import random
import sys
import tempfile
from pathlib import Path
from typing import List

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from flappy import constants as C  # noqa: E402
from flappy.daynight import SkyCycle  # noqa: E402
from flappy.entities import PipeManager, PipePair  # noqa: E402
from flappy.game import Game, State  # noqa: E402

FAILURES: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    status = "PASS" if cond else "FAIL"
    print(f"  [{status}] {name}" + (f" - {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def make_game() -> Game:
    tmp = Path(tempfile.mkdtemp(prefix="flappy_oscillate_"))
    C.BEST_SCORE_FILE = tmp / "best_score.json"
    return Game()


def start_playing(g: Game) -> None:
    g.action()            # MENU -> READY
    g.action()            # READY -> PLAYING


def _is_greenish(c) -> bool:
    return c[1] > 120 and c[1] > c[0] + 30 and c[1] > c[2] + 30


def _trajectory(seed: int, steps: int = 240) -> List[float]:
    """gap_center series of the first spawned pair under a seeded manager."""
    m = PipeManager()
    m.rng = random.Random(seed)
    m.update(C.PHYSICS_STEP, C.OSCILLATE_SCORE)
    pair = m.pairs[0]
    series = [pair.gap_center]
    for _ in range(steps - 1):
        m.update(C.PHYSICS_STEP, C.OSCILLATE_SCORE)
        series.append(pair.gap_center)
    return series


def test_threshold() -> None:
    print("oscillation threshold")
    m = PipeManager()
    m.rng = random.Random(5)
    m.update(C.PHYSICS_STEP, C.OSCILLATE_SCORE - 1)
    pair = m.pairs[0]
    check("no oscillation below the threshold", not pair.oscillating)
    centre = pair.gap_center
    for _ in range(120):
        m.update(C.PHYSICS_STEP, C.OSCILLATE_SCORE - 1)
    check("gap stays put below the threshold", pair.gap_center == centre,
          f"centre={pair.gap_center}")

    m2 = PipeManager()
    m2.rng = random.Random(5)
    m2.update(C.PHYSICS_STEP, C.OSCILLATE_SCORE)
    pair2 = m2.pairs[0]
    check("oscillation on at the threshold", pair2.oscillating)
    series = _trajectory(5, 120)
    check("gap drifts above the threshold",
          max(series) - min(series) > 1.0,
          f"range={max(series) - min(series):.2f}")


def test_determinism() -> None:
    print("seeded phases are deterministic")
    a = _trajectory(99)
    b = _trajectory(99)
    c = _trajectory(100)
    check("same seed, same trajectory", a == b)
    check("different seed, different trajectory", a != c)


def test_fairness_clamp() -> None:
    print("fairness: gap on-screen and drifting slowly")
    lo = C.PIPE_GAP_MARGIN + C.PIPE_GAP / 2.0
    hi = C.GROUND_Y - C.PIPE_GAP_MARGIN - C.PIPE_GAP / 2.0
    worst_step = 0.0
    for base in (lo, 100.0, hi):
        for phase in (0.0, math.pi / 2, math.pi, 3 * math.pi / 2):
            pair = PipePair(100.0, base, oscillate=True, phase=phase)
            pair.update(C.PHYSICS_STEP, 0.0)   # settle onto the sine first
            prev = pair.gap_center
            for _ in range(600):
                pair.update(C.PHYSICS_STEP, 0.0)
                check_ok = lo - 1e-9 <= pair.gap_center <= hi + 1e-9
                if not check_ok:
                    check("gap clamped on-screen", False,
                          f"centre={pair.gap_center}")
                    return
                worst_step = max(worst_step,
                                 abs(pair.gap_center - prev))
                prev = pair.gap_center
    check("gap clamped on-screen", True)
    gap_top = lo - C.PIPE_GAP / 2.0
    gap_bot = hi + C.PIPE_GAP / 2.0
    check("gap edges respect the margins",
          gap_top >= C.PIPE_GAP_MARGIN and gap_bot <= C.GROUND_Y
          - C.PIPE_GAP_MARGIN)
    bound = C.OSC_AMPLITUDE * C.OSC_OMEGA * C.PHYSICS_STEP
    check("drift rate bounded by amplitude x omega",
          worst_step <= bound + 1e-9, f"step={worst_step:.4f}")

    # Mode ramps: an insane-mode gap still clamps inside the margins.
    m = PipeManager()
    m.set_difficulty("insane")
    m.rng = random.Random(3)
    m.update(C.PHYSICS_STEP, C.OSCILLATE_SCORE)
    pair = m.pairs[0]
    ilo = C.PIPE_GAP_MARGIN + pair.gap / 2.0
    ihi = C.GROUND_Y - C.PIPE_GAP_MARGIN - pair.gap / 2.0
    inside = True
    for _ in range(300):
        pair.update(C.PHYSICS_STEP, 0.0)
        inside = inside and ilo - 1e-9 <= pair.gap_center <= ihi + 1e-9
    check("narrow gaps stay fair too", inside,
          f"gap={pair.gap} centre={pair.gap_center}")


def test_rendering_extremes() -> None:
    print("rendering at both oscillation extremes")
    surf = pygame.Surface((C.VIRT_W, C.VIRT_H), pygame.SRCALPHA)
    x = 100

    peak = PipePair(float(x), 100.0, oscillate=True, phase=math.pi / 2)
    peak.update(0.0, 0.0)                    # sin(pi/2)=1: gap pushed down
    check("peak gap centre", abs(peak.gap_center - 112.0) < 1e-9,
          f"centre={peak.gap_center}")
    peak.draw(surf)
    check("top pipe reaches into the static gap at peak",
          _is_greenish(surf.get_at((x, 80))[:3]))
    check("gap opening follows the cap at peak",
          not _is_greenish(surf.get_at((x, 90))[:3]))

    surf2 = pygame.Surface((C.VIRT_W, C.VIRT_H), pygame.SRCALPHA)
    trough = PipePair(float(x), 100.0, oscillate=True, phase=-math.pi / 2)
    trough.update(0.0, 0.0)                  # sin(-pi/2)=-1: gap pulled up
    check("trough gap centre", abs(trough.gap_center - 88.0) < 1e-9,
          f"centre={trough.gap_center}")
    trough.draw(surf2)
    check("bottom pipe reaches into the static gap at trough",
          _is_greenish(surf2.get_at((x, 132))[:3]))
    check("gap opening follows the cap at trough",
          not _is_greenish(surf2.get_at((x, 84))[:3]))


def test_ground_covers_overflow() -> None:
    print("ground hides the bottom-pipe overflow")
    g = make_game()
    start_playing(g)
    g.sky_cycle = SkyCycle()          # pin "day": no tint on the pixels
    g.pipes.pairs = []
    g.pipes._spawn_x = lambda: 400.0
    pair = PipePair(100.0, 100.0, oscillate=True, phase=math.pi / 2)
    pair.update(0.0, 0.0)
    g.pipes.pairs = [pair]
    g.bird.y = 40.0
    g.bird.vy = 0.0
    g.draw()
    check("pipe body visible above the ground line",
          _is_greenish(g.canvas.get_at((100, 190))[:3]))
    check("overflow below GROUND_Y covered by ground",
          not _is_greenish(g.canvas.get_at((100, C.GROUND_Y + 10))[:3]))


def test_real_game_follow_through() -> None:
    print("real Game: a bird tracking the live gap passes")
    g = make_game()
    start_playing(g)
    g.pipes.pairs = []
    g.pipes._spawn_x = lambda: 400.0
    g.score = C.OSCILLATE_SCORE
    g.update(C.PHYSICS_STEP)
    pair = g.pipes.pairs[0]
    check("spawn at the threshold oscillates", pair.oscillating,
          f"oscillating={pair.oscillating}")
    steps = 0
    while pair.x > 20.0 and g.state is State.PLAYING and steps < 2000:
        g.bird.y = pair.gap_center
        g.bird.vy = 0.0
        g.update(C.PHYSICS_STEP)
        steps += 1
    check("bird survives while tracking the drifting gap",
          g.state is State.PLAYING, f"state={g.state.name}")
    check("the drifting pair was scored", pair.scored)


def main() -> int:
    pygame.display.init()
    try:
        test_threshold()
        test_determinism()
        test_fairness_clamp()
        test_rendering_extremes()
        test_ground_covers_overflow()
        test_real_game_follow_through()
    finally:
        pygame.quit()

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S): {', '.join(FAILURES)}")
        return 1
    print("All oscillation tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
