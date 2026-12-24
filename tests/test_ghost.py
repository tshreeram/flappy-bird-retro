"""Headless tests for the best-run ghost replay (ROADMAP item 13).

Covers recording (per-frame altitude trace and flap events captured from
the real Game), promotion of the ghost only on a new best, profile
validation / migration of the ghost field, and rendering (translucent
ghost on screen while playing, hidden once the replay is exhausted or
outside the playing state).  Rendering checks toggle the ghost on and
off across two consecutive draws of identical state, so the pixel diff
isolates the ghost.  Deterministic: fixed timesteps, scripted inputs.
Runs standalone:

    python tests/test_ghost.py
"""
from __future__ import annotations

import datetime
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
from flappy import skins  # noqa: E402
from flappy.game import Game, State  # noqa: E402

FAILURES: list[str] = []
DT = C.PHYSICS_STEP
TODAY = datetime.date.today().strftime(skins.DATE_FORMAT)


def check(name: str, cond: bool, detail: str = "") -> None:
    status = "PASS" if cond else "FAIL"
    print(f"  [{status}] {name}" + (f" - {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def make_game() -> Game:
    tmp = Path(tempfile.mkdtemp(prefix="flappy_ghost_"))
    C.BEST_SCORE_FILE = tmp / "best_score.json"
    g = Game()
    g.pipes.rng = random.Random(1234)   # deterministic pipe worlds
    return g


def autopilot_step(g: Game) -> None:
    if g.state is State.PLAYING:
        threat = [p for p in g.pipes.pairs
                  if p.x + C.PIPE_W / 2 > C.BIRD_X - C.BIRD_HITBOX_R]
        ahead = [p for p in g.pipes.pairs if p.x > C.BIRD_X]
        candidates = sorted(threat or ahead, key=lambda p: p.x)
        target = candidates[0].gap_center if candidates else C.START_Y
        if g.bird.y > target + 12.0:
            g.action()


def fly_until_score(g: Game, score: int, cap_seconds: float) -> None:
    for _ in range(int(cap_seconds / DT)):
        if g.score >= score:
            return
        autopilot_step(g)
        g.update(DT)


def kill(g: Game) -> None:
    """Drop the bird out of the sky and wait for the game-over screen."""
    g.bird.vy = 300.0
    g.bird.y = C.GROUND_Y - C.BIRD_HITBOX_R - 1.0
    for _ in range(600):
        g.update(DT)
        if g.state is State.GAME_OVER:
            return


def canvas_diff(a: pygame.Surface, b: pygame.Surface) -> set:
    return {(x, y) for x in range(C.VIRT_W) for y in range(C.VIRT_H)
            if a.get_at((x, y)) != b.get_at((x, y))}


def synthetic_ghost(frames: list, flaps: list) -> dict:
    return {"frames": frames, "flaps": flaps, "score": 9, "date": TODAY}


def test_records_run() -> None:
    print("ghost records the run it flies")
    g = make_game()
    g._enter_ready()
    trace: list = []
    flap_marks: list = []
    real_update = g.bird.update
    real_flap = g._flap

    def spy(dt: float) -> None:
        real_update(dt)
        trace.append(g.bird.y)

    def wrapped_flap() -> None:
        flap_marks.append(g.ghost_frame)
        real_flap()

    g.bird.update = spy
    g._flap = wrapped_flap
    g._start_playing()
    fly_until_score(g, 3, 40.0)
    check("autopilot reached the target score", g.score >= 3,
          f"score={g.score}")
    kill(g)

    ghost = g.profile["ghost"]
    check("a new best promotes the ghost", isinstance(ghost, dict))
    if not isinstance(ghost, dict):
        return
    check("recorded frames match the flown altitude trace",
          ghost["frames"] == trace,
          f"ghost={len(ghost['frames'])} trace={len(trace)}")
    check("recorded flaps match the pressed flaps",
          ghost["flaps"] == flap_marks,
          f"ghost={ghost['flaps'][:5]} pressed={flap_marks[:5]}")
    check("the opening flap is recorded", ghost["flaps"][:1] == [0])
    check("ghost carries the run's score and date",
          ghost["score"] == g.score and ghost["date"] == TODAY,
          f"score={ghost['score']} date={ghost['date']}")
    check("trace covers the whole flight",
          len(trace) > 60 * 3 and all(
              0.0 <= y <= C.GROUND_Y + C.BIRD_HITBOX_R for y in trace),
          f"frames={len(trace)}")
    reloaded = skins.load_profile(C.BEST_SCORE_FILE)
    check("ghost survives the game's own save / reload",
          reloaded["ghost"] == ghost,
          f"reloaded={reloaded['ghost'] is not None}")


def test_only_new_best_replaces() -> None:
    print("only a new best replaces the ghost")
    g = make_game()
    g._enter_ready()
    g._start_playing()
    fly_until_score(g, 3, 40.0)
    score_a = g.score
    kill(g)
    ghost_a = g.profile["ghost"]
    check("first scoring run sets the ghost", ghost_a is not None
          and ghost_a["score"] == score_a)

    g.action()                       # GAME_OVER -> READY
    g._start_playing()
    kill(g)                          # score 0: not a new best
    check("worse run keeps the old ghost",
          g.profile["ghost"] == ghost_a,
          f"ghost={g.profile['ghost']}")

    g.action()
    g._start_playing()
    fly_until_score(g, score_a + 3, 90.0)
    score_b = g.score
    kill(g)
    ghost_b = g.profile["ghost"]
    check("better run replaces the ghost",
          ghost_b["score"] == score_b and score_b > score_a,
          f"a={score_a} b={score_b}")
    check("replaced ghost is the new flight, not a copy",
          ghost_b["frames"] != ghost_a["frames"]
          and len(ghost_b["frames"]) > len(ghost_a["frames"]) - 60)


def test_validation() -> None:
    print("ghost validation and migration")
    check("fresh profiles have no ghost",
          skins.default_profile()["ghost"] is None)
    check("profile without a ghost migrates to None",
          skins.validate_profile({"coins": 3})["ghost"] is None)
    valid = skins.validate_profile({"ghost": {
        "frames": [10, 20.5, 30.0], "flaps": [0, 2],
        "score": 5, "date": "2026-12-24"}})
    check("valid ghost survives validation",
          valid["ghost"] == {"frames": [10.0, 20.5, 30.0], "flaps": [0, 2],
                             "score": 5, "date": "2026-12-24"},
          f"ghost={valid['ghost']}")
    check("garbage ghost types drop to None",
          all(skins.validate_profile({"ghost": bad})["ghost"] is None
              for bad in ("nope", 7, [], {"frames": []},
                          {"frames": [1.0, "x"]},
                          {"frames": [True]},
                          {"frames": [1.0], "flaps": [1]},
                          {"frames": [1.0], "flaps": ["x"]},
                          {"frames": [1.0] * (C.GHOST_MAX_FRAMES + 1),
                           "flaps": []})))
    loose = skins.validate_profile({"ghost": {
        "frames": [1.0], "flaps": [], "score": "x", "date": "bogus"}})
    check("bad score / date fields default but keep the ghost",
          loose["ghost"] == {"frames": [1.0], "flaps": [],
                             "score": 0, "date": ""},
          f"ghost={loose['ghost']}")

    path = Path(tempfile.mkdtemp(prefix="flappy_ghost_v_")) / "p.json"
    profile = skins.default_profile()
    profile["ghost"] = synthetic_ghost([55.0, 60.0, 65.0], [1])
    skins.save_profile(path, profile)
    check("ghost survives a save / load round-trip",
          skins.load_profile(path)["ghost"]
          == {"frames": [55.0, 60.0, 65.0], "flaps": [1],
              "score": 9, "date": TODAY})


def test_ghost_drawn_while_playing() -> None:
    print("ghost is drawn on screen while playing")
    g = make_game()
    g._enter_ready()
    g.profile["ghost"] = synthetic_ghost([60.0] * 600, [5])
    g._start_playing()
    for _ in range(60):          # 0.5 s: the bird falls, the ghost stays up
        g.update(DT)
    check("the live run is playing", g.state is State.PLAYING,
          f"state={g.state}")
    g.draw()
    with_ghost = pygame.Surface((C.VIRT_W, C.VIRT_H))
    with_ghost.blit(g.canvas, (0, 0))
    g.profile["ghost"] = None
    g.draw()
    diff = canvas_diff(with_ghost, g.canvas)
    check("the ghost changes pixels", bool(diff), "diff is empty")
    xs = [x for x, _ in diff]
    ys = [y for _, y in diff]
    check("ghost pixels sit at the recorded altitude near the bird lane",
          bool(diff) and min(xs) >= C.BIRD_X - 16 and max(xs) <= C.BIRD_X + 16
          and min(ys) >= 44 and max(ys) <= 76,
          f"x=[{min(xs) if xs else '-'},{max(xs) if xs else '-'}] "
          f"y=[{min(ys) if ys else '-'},{max(ys) if ys else '-'}]")
    check("the player bird is well below the ghost",
          g.bird.y > 90.0, f"bird.y={g.bird.y}")


def test_ghost_exhausted_and_hidden() -> None:
    print("ghost stops when exhausted or off-play")
    g = make_game()
    g._enter_ready()
    g.profile["ghost"] = synthetic_ghost([60.0, 61.0], [])
    g._start_playing()
    for _ in range(10):
        g.update(DT)
    g.draw()
    with_ghost = pygame.Surface((C.VIRT_W, C.VIRT_H))
    with_ghost.blit(g.canvas, (0, 0))
    g.profile["ghost"] = None
    g.draw()
    check("exhausted replay draws nothing",
          not canvas_diff(with_ghost, g.canvas))

    g2 = make_game()
    g2._enter_ready()
    g2.profile["ghost"] = synthetic_ghost([60.0] * 600, [])
    g2.draw()
    with_ghost = pygame.Surface((C.VIRT_W, C.VIRT_H))
    with_ghost.blit(g2.canvas, (0, 0))
    g2.profile["ghost"] = None
    g2.draw()
    check("ready screen shows no ghost",
          not canvas_diff(with_ghost, g2.canvas))


def main() -> int:
    pygame.quit()  # make sure we start from a clean slate
    try:
        test_records_run()
        test_only_new_best_replaces()
        test_validation()
        test_ghost_drawn_while_playing()
        test_ghost_exhausted_and_hidden()
    finally:
        pygame.quit()

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S): {', '.join(FAILURES)}")
        return 1
    print("All ghost tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
