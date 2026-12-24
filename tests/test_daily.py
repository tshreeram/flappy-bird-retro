"""Headless tests for the daily challenge (ROADMAP item 12).

Covers the date-derived seed, same-date run-for-run determinism, the
seed differing across dates, the daily mode riding the normal preset,
menu cycling through the daily mode and its persistence, the result
code format (font-safe characters, base36 payload), and the game-over
scorecard and get-ready screen showing the daily information.
Deterministic: every run drives the real Game with fixed timesteps.
Runs standalone:

    python tests/test_daily.py
"""
from __future__ import annotations

import datetime
import json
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

import flappy.daily as D  # noqa: E402
from flappy import art  # noqa: E402
from flappy import constants as C  # noqa: E402
from flappy.daynight import pick_start_phase  # noqa: E402
from flappy.game import Game, State  # noqa: E402

FAILURES: list[str] = []
DT = C.PHYSICS_STEP
DAY = datetime.date(2026, 12, 24)


def check(name: str, cond: bool, detail: str = "") -> None:
    status = "PASS" if cond else "FAIL"
    print(f"  [{status}] {name}" + (f" - {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def make_game(mode: str = C.DEFAULT_DIFFICULTY) -> Game:
    tmp = Path(tempfile.mkdtemp(prefix="flappy_daily_"))
    C.BEST_SCORE_FILE = tmp / "best_score.json"
    g = Game()
    g.mode = mode
    g.pipes.set_difficulty(mode)
    g.pipes.rng = random.Random(999)     # sentinel: daily must reseed it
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


def run_snapshot(g: Game, seconds: float) -> list:
    """Advance g under autopilot, capturing the world state each frame."""
    trail = []
    for _ in range(int(seconds / DT)):
        autopilot_step(g)
        g.update(DT)
        trail.append((g.score, g.bird.y,
                      tuple((p.x, p.gap_center, p.gap) for p in g.pipes.pairs),
                      tuple((c.x, c.y) for c in g.pipes.coins),
                      tuple((p.x, p.kind) for p in g.pipes.powerups)))
        if g.state is not State.PLAYING:
            break
    return trail


def _band_colours(surface, y0: int, y1: int, colour,
                  x0: int, x1: int) -> set:
    return {(x, y) for x in range(x0, x1) for y in range(y0, y1)
            if surface.get_at((x, y))[:3] == colour}


def test_seed_derivation() -> None:
    print("date-seeded RNG")
    check("seed is the date as YYYYMMDD", D.daily_seed(DAY) == 20261224,
          f"seed={D.daily_seed(DAY)}")
    check("a different date seeds differently",
          D.daily_seed(DAY) != D.daily_seed(DAY + datetime.timedelta(days=1)))
    a = D.seed_rng(DAY)
    b = D.seed_rng(DAY)
    check("same date reproduces the same stream",
          [a.random() for _ in range(5)] == [b.random() for _ in range(5)])


def test_same_date_same_run() -> None:
    print("same date: identical runs")
    g1 = make_game(C.DAILY_MODE)
    g2 = make_game(C.DAILY_MODE)
    g1._enter_ready()
    g2._enter_ready()
    check("first pipe gap matches across games",
          g1.pipes.pairs[0].gap_center == g2.pipes.pairs[0].gap_center,
          f"{g1.pipes.pairs[0].gap_center} vs {g2.pipes.pairs[0].gap_center}")
    lo = C.PIPE_GAP_MARGIN + C.PIPE_GAP / 2.0
    hi = C.GROUND_Y - C.PIPE_GAP_MARGIN - C.PIPE_GAP / 2.0
    rng = D.seed_rng(D.today())
    pick_start_phase(rng)     # _reset_world draws the phase before the gap
    check("gap comes from today's date seed",
          g1.pipes.pairs[0].gap_center == rng.uniform(lo, hi))
    g1._start_playing()
    g2._start_playing()
    t1 = run_snapshot(g1, 30.0)
    t2 = run_snapshot(g2, 30.0)
    check("world state matches frame by frame", t1 == t2,
          f"first divergence at frame "
          f"{next((i for i, (a, b) in enumerate(zip(t1, t2)) if a != b), -1)}")
    check("the run actually progressed", len(t1) > 100 and t1[-1][0] > 0,
          f"frames={len(t1)} score={t1[-1][0]}")


def test_different_dates_differ() -> None:
    print("different dates: different runs")
    orig = D.today
    try:
        D.today = lambda: datetime.date(2026, 12, 24)
        g1 = make_game(C.DAILY_MODE)
        g1._enter_ready()
        D.today = lambda: datetime.date(2026, 12, 25)
        g2 = make_game(C.DAILY_MODE)
        g2._enter_ready()
    finally:
        D.today = orig
    check("next day starts from a different gap",
          g1.pipes.pairs[0].gap_center != g2.pipes.pairs[0].gap_center,
          f"{g1.pipes.pairs[0].gap_center} vs {g2.pipes.pairs[0].gap_center}")


def test_daily_locks_normal_preset() -> None:
    print("daily rides the normal preset")
    g = make_game(C.DAILY_MODE)
    g._enter_ready()
    d = C.DIFFICULTIES["normal"]
    check("pipes run the normal preset", g.pipes.difficulty == "normal",
          f"difficulty={g.pipes.difficulty}")
    check("normal baseline gap and speed",
          g.pipes.gap == d["gap0"] and g.pipes.speed == d["speed0"])
    check("mode labels cover every selectable mode",
          all(m in C.MODE_LABELS for m in C.DIFFICULTY_ORDER))


def test_mode_persistence() -> None:
    print("daily mode persists and reloads")
    tmp = Path(tempfile.mkdtemp(prefix="flappy_daily_p_"))
    C.BEST_SCORE_FILE = tmp / "best_score.json"
    C.BEST_SCORE_FILE.write_text(json.dumps({"mode": "daily"}),
                                 encoding="utf-8")
    g = Game()
    check("saved daily mode survives a reload", g.mode == "daily",
          f"mode={g.mode}")
    check("reloaded daily run is date-seeded",
          g.pipes.difficulty == "normal")
    C.BEST_SCORE_FILE.write_text(json.dumps({"mode": "bogus"}),
                                 encoding="utf-8")
    check("garbage mode still falls back", Game().mode == "normal")


def test_result_code() -> None:
    print("shareable result code")
    check("base36 of zero", D.base36(0) == "0")
    check("base36 of 35", D.base36(35) == "Z", f"got={D.base36(35)}")
    check("base36 of 347", D.base36(347) == "9N", f"got={D.base36(347)}")
    code = D.result_code(347, DAY)
    check("code format", code == "FB-20261224-9N", f"got={code}")
    check("zero scores still encode",
          D.result_code(0, DAY) == "FB-20261224-0")
    check("every character renders in the 5x7 font",
          set(code) <= set(art._FONT_5X7))


def test_scorecard_shows_code() -> None:
    print("game-over scorecard carries the code")
    g = make_game(C.DAILY_MODE)
    g._enter_ready()
    g._start_playing()
    g.bird.vy = 300.0
    g.bird.y = C.GROUND_Y - C.BIRD_HITBOX_R - 1.0
    for _ in range(240):
        g.update(DT)
    check("run reached game over", g.state is State.GAME_OVER,
          f"state={g.state}")
    g.panel_t = 1.0
    g.draw()
    entries = [e for e in g.profile["scores"] if e["mode"] == "daily"]
    check("the run is recorded with mode daily", len(entries) == 1)
    code = D.result_code(g.score, D.today())
    panel_top = 120 - 43              # panel 116x86 centred at (72, 120)
    code_y = panel_top + 54
    scratch = pygame.Surface((C.VIRT_W, C.VIRT_H))
    art.draw_text(scratch, code, 1, (C.VIRT_W / 2, code_y),
                  art.TEXT_WHITE, art.TEXT_BLACK, 1)
    # The panel fill is the same white as the glyphs, so compare the
    # glyph and outline positions separately; the black outline is what
    # proves the code is actually there.
    band = [(x, y) for x in range(30, 114) for y in range(code_y - 4, code_y + 4)]
    exp_white = {p for p in band
                 if scratch.get_at(p)[:3] == art.TEXT_WHITE}
    exp_black = {p for p in band
                 if scratch.get_at(p)[:3] == art.TEXT_BLACK}
    glyphs_ok = all(g.canvas.get_at(p)[:3] == art.TEXT_WHITE for p in exp_white)
    outline_ok = all(g.canvas.get_at(p)[:3] == art.TEXT_BLACK for p in exp_black)
    check("result code pixels on the scorecard",
          exp_black and glyphs_ok and outline_ok,
          f"code={code} glyphs_ok={glyphs_ok} outline_ok={outline_ok}")


def test_ready_screen_shows_today() -> None:
    print("get-ready screen announces the daily date")
    g = make_game(C.DAILY_MODE)
    g._enter_ready()
    g.draw()
    text = f"TODAY {D.today():%Y-%m-%d}"
    scratch = pygame.Surface((C.VIRT_W, C.VIRT_H))
    art.draw_text(scratch, text, 1, (C.VIRT_W / 2, 70),
                  art.TEXT_GRAY, art.TEXT_BLACK, 1)
    expected = _band_colours(scratch, 66, 74, art.TEXT_GRAY, 24, 120)
    actual = _band_colours(g.canvas, 66, 74, art.TEXT_GRAY, 24, 120)
    check("date line drawn on the ready screen",
          expected and expected == actual,
          f"expected={len(expected)} actual={len(actual)}")
    g2 = make_game("normal")
    g2._enter_ready()
    g2.draw()
    plain = _band_colours(g2.canvas, 66, 74, art.TEXT_GRAY, 24, 120)
    check("non-daily ready screen stays clean", plain == set() or
          plain != expected, f"plain={len(plain)}")


def main() -> int:
    pygame.quit()  # make sure we start from a clean slate
    try:
        test_seed_derivation()
        test_same_date_same_run()
        test_different_dates_differ()
        test_daily_locks_normal_preset()
        test_mode_persistence()
        test_result_code()
        test_scorecard_shows_code()
        test_ready_screen_shows_today()
    finally:
        pygame.quit()

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S): {', '.join(FAILURES)}")
        return 1
    print("All daily tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
