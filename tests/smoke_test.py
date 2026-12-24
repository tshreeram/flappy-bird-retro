"""Headless smoke tests for the retro Flappy Bird clone.

Drives the real :class:`flappy.game.Game` with the SDL dummy video/audio
drivers and exercises the core mechanics: physics, scoring, death,
restart flow, best-score persistence, pause/mute, and a 60-second
bot-played run to shake out rare crashes.

Run with:

    python tests/smoke_test.py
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

from flappy import art  # noqa: E402
from flappy import audio as A  # noqa: E402
from flappy import constants as C  # noqa: E402
from flappy.entities import Coin, PipePair  # noqa: E402
from flappy.game import Game, State  # noqa: E402
from flappy import skins  # noqa: E402

FAILURES: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    status = "PASS" if cond else "FAIL"
    print(f"  [{status}] {name}" + (f" - {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def make_game() -> Game:
    """Create a game with best-score persistence pointed at a temp file."""
    tmp = Path(tempfile.mkdtemp(prefix="flappy_test_"))
    C.BEST_SCORE_FILE = tmp / "best_score.json"
    return Game()


def start_playing(g: Game) -> None:
    g.action()            # MENU -> READY
    g.action()            # READY -> PLAYING


def test_bird_physics(g: Game) -> None:
    print("bird physics")
    g.bird.vy = 0.0  # isolate gravity from the flap impulse of the transition
    y0 = g.bird.y
    g.update(1 / 120)
    check("gravity pulls bird down", g.bird.y > y0)
    g.bird.flap()
    check("flap sets upward velocity", g.bird.vy < 0)
    y1 = g.bird.y
    for _ in range(30):
        g.update(1 / 120)
    check("flap lifts the bird", g.bird.y < y1)


def test_scoring(g: Game) -> None:
    print("scoring")
    # Place a pair just *behind* the bird, centred on its altitude, so the
    # bird is inside the gap (no collision) and the pipe counts as passed.
    pair = PipePair(C.BIRD_X - 1.0, g.bird.y)
    g.pipes.pairs.append(pair)
    g.update(1 / 120)
    check("passing a pipe scores a point", g.score == 1, f"score={g.score}")
    g.update(1 / 120)
    check("a pipe only scores once", g.score == 1, f"score={g.score}")


def test_death_and_restart() -> None:
    print("death / game over / restart")
    g = make_game()
    start_playing(g)
    g.score = 7
    # Force a collision with the bottom pipe of a freshly placed pair.
    pair = PipePair(C.BIRD_X + 8.0, g.bird.y - 220.0)
    g.pipes.pairs.append(pair)
    g.update(1 / 120)
    check("pipe collision kills the bird", g.state is State.DYING,
          f"state={g.state}")
    for _ in range(240):  # 2 simulated seconds
        g.update(1 / 120)
    check("death leads to game over", g.state is State.GAME_OVER,
          f"state={g.state}")
    check("best score updated", g.best == 7, f"best={g.best}")
    import json
    saved = json.loads(Path(C.BEST_SCORE_FILE).read_text())
    check("best score persisted", saved.get("best") == 7, f"file={saved}")

    g.action()  # GAME_OVER -> READY
    check("restart goes to get-ready", g.state is State.READY)
    check("score reset on restart", g.score == 0)
    check("bird reset on restart", g.bird.vy == 0.0)
    check("best kept across restart", g.best == 7)
    g.action()  # READY -> PLAYING
    check("restart resumes play", g.state is State.PLAYING)

    # Ground death path (give the bird a downward velocity first, because
    # the READY->PLAYING transition applied an upward flap impulse).
    g.bird.vy = 300.0
    g.bird.y = C.GROUND_Y - C.BIRD_HITBOX_R - 1.0
    g.update(1 / 120)
    check("ground collision kills the bird", g.state is State.DYING,
          f"state={g.state}")


def test_pause_and_mute(g: Game) -> None:
    print("pause / mute")
    start_playing(g)
    g._handle_key(pygame.K_p)
    check("P pauses", g.paused)
    y = g.bird.y
    g.update(1 / 120)
    check("simulation frozen while paused", g.bird.y == y)
    g._handle_key(pygame.K_p)
    check("P resumes", not g.paused)
    muted = g.audio.toggle_mute()
    check("M toggles mute", muted is True)
    g.audio.toggle_mute()

    # ESC while paused closes the settings overlay; the run keeps going.
    g.paused = True
    g._handle_key(pygame.K_ESCAPE)
    check("ESC closes the pause overlay", g.paused is False)
    check("ESC keeps the run playing", g.state is State.PLAYING,
          f"state={g.state}")
    g.bird.vy = 100.0  # downward, so the flap impulse is observable
    g.action()
    check("game playable after ESC from pause", g.bird.vy < 0)


def _band_whites(surface, y0: int, y1: int) -> set:
    return {(x, y) for x in range(C.VIRT_W) for y in range(y0, y1)
            if surface.get_at((x, y))[:3] == art.TEXT_WHITE}


def _check_overlay_line(canvas, text: str, y: int, name: str) -> None:
    """The overlay text band on ``canvas`` must match ``text`` rendered by
    the game's own font, pixel for pixel."""
    scratch = pygame.Surface((C.VIRT_W, C.VIRT_H), pygame.SRCALPHA)
    art.draw_text(scratch, text, 1, (C.VIRT_W / 2, y),
                  art.TEXT_WHITE, art.TEXT_BLACK, 1)
    expected = _band_whites(scratch, y - 3, y + 4)
    actual = _band_whites(canvas, y - 3, y + 4)
    check(name, bool(expected) and actual == expected,
          f"expected={len(expected)} actual={len(actual)}")


def _band_colours(surface, y0: int, y1: int, colour,
                  x0: int, x1: int) -> set:
    return {(x, y) for x in range(x0, x1) for y in range(y0, y1)
            if surface.get_at((x, y))[:3] == colour}


def _check_menu_row(canvas, text: str, y: int, name: str) -> None:
    """A left-aligned leaderboard row must match the game's own font, pixel
    for pixel; rows start at x=40 like :meth:`Game._draw_left`."""
    scratch = pygame.Surface((C.VIRT_W, C.VIRT_H), pygame.SRCALPHA)
    art.draw_text(scratch, text, 1, (40 + (len(text) * 6 - 1) / 2, y),
                  art.TEXT_WHITE, art.TEXT_BLACK, 1)
    expected = _band_whites(scratch, y - 3, y + 4)
    actual = _band_whites(canvas, y - 3, y + 4)
    check(name, bool(expected) and actual == expected,
          f"expected={len(expected)} actual={len(actual)}")


def test_pause_settings() -> None:
    print("pause settings: volume / brightness")
    import json

    g = make_game()
    check("default volume is 100%", g.profile["volume"] == 1.0)
    check("default brightness is 100%", g.profile["brightness"] == 1.0)

    # --- the overlay renders the current settings while paused -------------
    start_playing(g)
    g._handle_key(pygame.K_p)
    check("P opens the settings overlay", g.paused)
    y0, x0 = g.bird.y, g.pipes.pairs[0].x
    g.update(1 / 120)
    g.update(1 / 120)
    check("bird frozen while paused", g.bird.y == y0)
    check("pipes frozen while paused", g.pipes.pairs[0].x == x0)
    g.draw()
    _check_overlay_line(g.canvas, "PAUSED", 100, "PAUSED title rendered")
    _check_overlay_line(g.canvas, "VOLUME 100%", 116, "volume line rendered")
    _check_overlay_line(g.canvas, "BRIGHTNESS 100%", 128,
                        "brightness line rendered")
    _check_overlay_line(g.canvas, "P-RESUME", 170, "resume hint rendered")
    glyph = pygame.Surface((C.VIRT_W, C.VIRT_H), pygame.SRCALPHA)
    art.draw_text(glyph, "%", 1, (C.VIRT_W / 2, 116),
                  art.TEXT_WHITE, art.TEXT_BLACK, 1)
    check("percent glyph renders", len(_band_whites(glyph, 113, 120)) > 4)
    hash_surf = pygame.Surface((C.VIRT_W, C.VIRT_H), pygame.SRCALPHA)
    art.draw_text(hash_surf, "#", 1, (C.VIRT_W / 2, 116),
                  art.TEXT_WHITE, art.TEXT_BLACK, 1)
    check("hash glyph renders", len(_band_whites(hash_surf, 113, 120)) > 4)

    # --- arrows tune the settings in 10% steps, clamped at both ends -------
    g._handle_key(pygame.K_LEFT)
    check("LEFT lowers volume 10%", abs(g.profile["volume"] - 0.9) < 1e-9)
    for _ in range(12):
        g._handle_key(pygame.K_LEFT)
    check("volume clamps at 0%", g.profile["volume"] == 0.0)
    for _ in range(25):
        g._handle_key(pygame.K_RIGHT)
    check("volume clamps at 100%", g.profile["volume"] == 1.0)
    g._handle_key(pygame.K_UP)
    check("UP raises brightness 10%",
          abs(g.profile["brightness"] - 1.1) < 1e-9)
    for _ in range(12):
        g._handle_key(pygame.K_UP)
    check("brightness clamps at 150%", g.profile["brightness"] == 1.5)
    for _ in range(15):
        g._handle_key(pygame.K_DOWN)
    check("brightness clamps at 50%", g.profile["brightness"] == 0.5)

    # --- settings persist and reload ---------------------------------------
    g._handle_key(pygame.K_LEFT)    # volume -> 0.9
    g._handle_key(pygame.K_UP)      # brightness -> 0.6
    saved = json.loads(Path(C.BEST_SCORE_FILE).read_text())
    check("volume persisted", saved.get("volume") == 0.9, f"file={saved}")
    check("brightness persisted", saved.get("brightness") == 0.6,
          f"file={saved}")
    g3 = Game()
    check("reloaded game restores volume", g3.profile["volume"] == 0.9)
    check("reloaded game restores brightness", g3.profile["brightness"] == 0.6)

    # --- in the menu the same arrows tune settings instead of cycling ------
    g2 = make_game()
    g2._handle_key(pygame.K_p)
    check("P pauses in the menu", g2.paused)
    g2._handle_key(pygame.K_DOWN)
    g2._handle_key(pygame.K_LEFT)
    check("menu arrows tune settings while paused",
          g2.profile["brightness"] == 0.9 and g2.profile["volume"] == 0.9,
          f"vol={g2.profile['volume']} bright={g2.profile['brightness']}")
    check("menu skin cycling blocked while paused",
          g2.profile["skin"] == "classic")
    check("menu mode cycling blocked while paused", g2.mode == "normal")
    g2._handle_key(pygame.K_p)
    check("P closes the overlay in the menu", not g2.paused)

    # --- the volume seam reaches the mixer objects --------------------------
    if not g.audio.available:
        print("  [SKIP] audio unavailable in this environment")
    else:
        g.audio.set_volume(0.5)
        check("set_volume(0.5) scales sfx output",
              abs(g.audio._sfx["flap"].get_volume()
                  - C.SFX_VOLUME * 0.5) < 1e-6,
              f"got={g.audio._sfx['flap'].get_volume()}")
        g.audio.toggle_mute()
        check("mute drives sfx volume to zero",
              g.audio._sfx["flap"].get_volume() == 0.0)
        g.audio.toggle_mute()
        check("unmute restores scaled sfx volume",
              abs(g.audio._sfx["flap"].get_volume()
                  - C.SFX_VOLUME * 0.5) < 1e-6)
        mv = pygame.mixer.music.get_volume()
        check("set_volume(0.5) scales music output",
              abs(mv - C.MUSIC_VOLUME * 0.5) <= 0.005, f"music={mv}")
        g.audio.set_volume(5.0)
        check("set_volume clamps above 1.0", g.audio.volume == 1.0)
        g.audio.set_volume(-1.0)
        check("set_volume clamps below 0.0", g.audio.volume == 0.0)
        g.audio.set_volume(1.0)

    # --- validate_profile repairs out-of-range settings --------------------
    bad = skins.validate_profile({"coins": 0, "owned": ["classic"],
                                  "skin": "classic", "volume": 5.0,
                                  "brightness": -2.0})
    check("validate clamps volume to 1.0", bad["volume"] == 1.0)
    check("validate clamps brightness to 0.5", bad["brightness"] == 0.5)
    missing = skins.validate_profile({"coins": 0, "owned": ["classic"],
                                      "skin": "classic"})
    check("missing settings fall back to defaults",
          missing["volume"] == 1.0 and missing["brightness"] == 1.0)

    # --- brightness changes rendered pixels ---------------------------------
    g.pipes.rng = random.Random(1)      # deterministic "day" start phase
    g._enter_menu()
    g.update(1 / 120)
    g.profile["brightness"] = 1.0
    g.draw()
    px0 = g.canvas.get_at((72, 5))[:3]
    check("neutral brightness leaves the sky untouched", px0 == C.SKY_COLOR,
          f"pixel={px0}")
    for b, alpha, white in ((0.5, int(0.5 * 255), False),
                            (1.5, int(0.5 * 170), True)):
        g.profile["brightness"] = b
        g.draw()
        px = g.canvas.get_at((72, 5))[:3]
        exp = tuple(int(s * (255 - alpha) / 255
                        + (255 if white else 0) * alpha / 255) for s in px0)
        check(f"brightness {round(b * 100)}% blends by alpha {alpha}",
              all(abs(px[i] - exp[i]) <= 2 for i in range(3)),
              f"got={px} expected~{exp}")


def test_audio_assets(g: Game) -> None:
    print("audio")
    if not g.audio.available:
        print("  [SKIP] audio unavailable in this environment")
        return
    check("sound effects generated",
          set(g.audio._sfx) == {"flap", "score", "hit", "blip",
                                "gameover", "coin", "powerup"})
    for name, sound in g.audio._sfx.items():
        check(f"sfx '{name}' has duration", sound.get_length() > 0.05,
              f"len={sound.get_length()}")
    check("music loop generated",
          g.audio._music_data is not None and len(g.audio._music_data) > 1000,
          f"len={len(g.audio._music_data or b'')}")

    # Decode the rendered music and verify it is audible (not silent,
    # not clipping into a square wave).
    import array
    import io
    import wave
    with wave.open(io.BytesIO(g.audio._music_data)) as w:
        raw = w.readframes(w.getnframes())
    samples = array.array("h")
    samples.frombytes(raw)
    peak = max(abs(s) for s in samples)
    rms = (sum(s * s for s in samples) / len(samples)) ** 0.5
    check("music audible", peak > 3000, f"peak={peak}")
    check("music has dynamic range", rms > 500, f"rms={rms}")
    check("music not hard-clipped", peak < 32767, f"peak={peak}")


def test_soft_cues() -> None:
    """Regression pin: UI cues must stay short, tonal and cleanly decaying.

    The old swoosh was a 0.5 s white-noise whoosh.  These checks fail if
    that texture - or any long noisy tail - comes back.
    """
    print("audio: soft cues (regression)")
    if A.np is None:
        print("  [SKIP] numpy unavailable in this environment")
        return
    np = A.np

    rng = np.random.default_rng(99)  # independent of the engine's seed

    def tonal_frac(sig, lo: float, hi: float) -> float:
        spec = np.abs(np.fft.rfft(sig)) ** 2
        freqs = np.fft.rfftfreq(len(sig), 1.0 / C.SAMPLE_RATE)
        band = (freqs >= lo) & (freqs <= hi)
        return float(spec[band].sum() / spec.sum())

    blip = A._sfx_blip(rng)
    n30 = len(blip) * 3 // 10
    early = float((blip[:n30] ** 2).sum())
    late = float((blip[-n30:] ** 2).sum())
    blip_tonal = tonal_frac(blip, 600, 1000)
    check("menu blip is short (<= 0.15 s)",
          len(blip) / C.SAMPLE_RATE <= 0.15,
          f"dur={len(blip) / C.SAMPLE_RATE:.3f}s")
    check("menu blip is tonal, not noise", blip_tonal > 0.5,
          f"tonal={blip_tonal:.2f}")
    check("menu blip has no sustained tail", late < 0.1 * early,
          f"late/early={late / max(early, 1e-12):.4f}")

    cue = A._sfx_gameover(rng)
    cue_tonal = tonal_frac(cue, 200, 400)
    check("game-over cue is short (<= 0.55 s)",
          len(cue) / C.SAMPLE_RATE <= 0.55,
          f"dur={len(cue) / C.SAMPLE_RATE:.3f}s")
    check("game-over cue is tonal, not noise", cue_tonal > 0.5,
          f"tonal={cue_tonal:.2f}")


def _is_greenish(c) -> bool:
    return c[1] > 120 and c[1] > c[0] + 30 and c[1] > c[2] + 30


def _pipe_body_visible(canvas, x: int, y0: int, y1: int) -> bool:
    """Majority of a pixel spread along the pipe column must be pipe-green.

    A single pixel is not enough: overlay text lines ("GET READY" at y=56,
    "SPACE / CLICK TO FLAP!" at y=160) and random gap spawns mean any one
    pixel of the pipe column can legitimately be covered.
    """
    ys = list(range(max(0, y0), min(C.VIRT_H, y1), 3))
    hits = sum(1 for y in ys if _is_greenish(canvas.get_at((x, y))[:3]))
    return hits >= (len(ys) + 1) // 2


def test_rendering(g: Game) -> None:
    """Pixel-level checks standing in for visual inspection."""
    print("rendering")
    check("window size", g.screen.get_size() == (C.WINDOW_W, C.WINDOW_H))
    canvas = g.canvas

    # --- MENU: sky, ground and title text are drawn -----------------------
    # Both world resets below must start on "day": the menu-sky check pins
    # the raw sky colour, and the tint of any other phase would wash the
    # bird/pipe sprites that later checks compare exactly.
    g.pipes.rng = random.Random(7)
    g._enter_menu()
    g.update(1 / 120)
    g.draw()
    check("menu sky drawn", canvas.get_at((72, 5))[:3] == C.SKY_COLOR)
    check("menu ground drawn",
          canvas.get_at((72, C.GROUND_Y + 30))[:3] != C.SKY_COLOR)
    whites = sum(1 for bx in range(34, 110) for by in range(28, 52)
                 if canvas.get_at((bx, by))[:3] == art.TEXT_WHITE)
    check("menu title rendered", whites > 100, f"white pixels={whites}")

    # --- READY: first pipe with an open gap --------------------------------
    g._enter_ready()
    g.update(1 / 120)
    g.draw()
    pair = g.pipes.pairs[0]
    x = int(pair.x)
    gap_top = int(pair.gap_center - C.PIPE_GAP / 2)
    gap_bot = int(pair.gap_center + C.PIPE_GAP / 2)
    check("pipe body above gap",
          _pipe_body_visible(canvas, x, gap_top - 40, gap_top - 4))
    check("pipe body below gap",
          _pipe_body_visible(canvas, x, gap_bot + 4, gap_bot + 40))
    # Sample inside the gap but above the skyline strip (y < 144); a cloud
    # may drift in front, so only require that the pipe is *not* there.
    y_sky = min(max(int(pair.gap_center), gap_top + 4), 135)
    check("gap is open (no pipe)", not _is_greenish(canvas.get_at((x, y_sky))[:3]))

    # --- PLAYING: the bird sprite is drawn at its position ----------------
    g.action()  # READY -> PLAYING
    g.bird.y = 100.0
    g.update(1 / 120)
    g.draw()
    found = any(canvas.get_at((bx, by))[:3] == art.BODY
                for bx in range(36, 53) for by in range(93, 107))
    check("bird sprite rendered", found)

    # --- GAME OVER: panel and banner are drawn ----------------------------
    g._die()
    for _ in range(120):
        g.update(1 / 120)
    check("reached game over", g.state is State.GAME_OVER)
    g.panel_t = 1.0
    g.draw()
    check("score panel drawn",
          canvas.get_at((C.VIRT_W // 2, 120))[:3] == art.PANEL)
    reds = sum(1 for bx in range(40, 104) for by in range(44, 60)
               if canvas.get_at((bx, by))[:3] == art.TEXT_RED)
    check("GAME OVER banner rendered", reds > 20, f"red pixels={reds}")

    # --- present step: upscale + CRT scanlines ----------------------------
    g.draw()
    row0 = g.screen.get_at((100, 0))[:3]
    row1 = g.screen.get_at((100, 1))[:3]
    check("scanlines darken every 3rd row", row0 != row1 and row0[2] <= row1[2],
          f"row0={row0} row1={row1}")


def test_difficulty_modes() -> None:
    print("difficulty modes")
    g = make_game()
    check("default mode is normal", g.mode == "normal")
    check("baseline gap at score 0", g.pipes.gap == C.PIPE_GAP)
    check("baseline speed at score 0", g.pipes.speed == C.PIPE_SPEED)

    g._handle_key(pygame.K_RIGHT)
    check("arrow cycles to insane", g.mode == "insane")
    d = C.DIFFICULTIES["insane"]
    check("insane preset applied",
          g.pipes.gap == d["gap0"] and g.pipes.speed == d["speed0"])
    g._handle_key(pygame.K_RIGHT)
    check("insane wraps forward into daily", g.mode == C.DAILY_MODE)
    dn = C.DIFFICULTIES["normal"]
    check("daily rides the normal preset",
          g.pipes.gap == dn["gap0"] and g.pipes.speed == dn["speed0"])
    g._handle_key(pygame.K_RIGHT)
    check("daily wraps forward to chill", g.mode == "chill")
    g._handle_key(pygame.K_LEFT)
    check("chill wraps backward to daily", g.mode == C.DAILY_MODE)

    import json
    saved = json.loads(Path(C.BEST_SCORE_FILE).read_text())
    check("mode persisted", saved.get("mode") == C.DAILY_MODE)

    g._enter_ready()
    check("first pipe uses mode gap",
          g.pipes.pairs[0].gap == C.DIFFICULTIES["normal"]["gap0"])

    # The ramp rises with score and clamps at the preset bounds.
    g.pipes.set_difficulty("normal")
    g.pipes.update(0.0, 10)
    check("ramp raises speed with score", g.pipes.speed == 78.0 + 1.2 * 10)
    check("ramp narrows gap with score", g.pipes.gap == C.PIPE_GAP - 0.5 * 10)
    g.pipes.update(0.0, 200)
    check("speed clamped at max",
          g.pipes.speed == C.DIFFICULTIES["normal"]["speed_max"])
    check("gap clamped at min",
          g.pipes.gap == C.DIFFICULTIES["normal"]["gap_min"])

    # Live play feeds the current score into the ramp.
    g2 = make_game()
    start_playing(g2)
    g2.score = 30
    g2.update(1 / 120)
    check("live ramp follows score",
          abs(g2.pipes.speed - (78.0 + 1.2 * 30)) < 0.5,
          f"speed={g2.pipes.speed}")


def test_day_night() -> None:
    print("day / night cycle")
    from flappy.daynight import SkyCycle, phase_for_score
    check("phase advances every 10 points",
          phase_for_score(9) == "day" and phase_for_score(10) == "dusk"
          and phase_for_score(20) == "night" and phase_for_score(30) == "dawn"
          and phase_for_score(40) == "day")
    cyc = SkyCycle()
    cyc.update(1 / 120, 0)
    check("day sky is the baseline colour", cyc.sky == C.SKY_COLOR)
    check("day has no tint", cyc.tint_alpha == 0)
    cyc.update(10.0, 20)
    check("night sky converges", cyc.sky == C.PHASE_SKY["night"],
          f"sky={cyc.sky}")
    check("stars fully visible at night", cyc.night > 0.99)
    check("night tint applied", cyc.tint_alpha == C.PHASE_TINT["night"][1])
    cyc.update(10.0, 0)
    check("day restored", cyc.sky == C.SKY_COLOR and cyc.night < 0.01)

    g = make_game()
    g.sky_cycle = SkyCycle()          # deterministic "day" start phase
    g.score = 20
    for _ in range(240):
        g.update(1 / 120)
    g.draw()
    row = [g.canvas.get_at((x, 5))[:3] for x in range(10, 134, 4)]
    check("night sky rendered on canvas",
          row.count(C.PHASE_SKY["night"]) >= len(row) - 1,
          f"row={set(row)}")


def test_day_night_start() -> None:
    print("day / night: weighted random start")
    from flappy.daynight import SkyCycle, pick_start_phase

    # --- distribution: day dominates, the rest share the remainder ---------
    rng = random.Random(4242)
    counts = dict.fromkeys(C.DAY_NIGHT_PHASES, 0)
    n = 2000
    for _ in range(n):
        counts[pick_start_phase(rng)] += 1
    frac = {p: counts[p] / n for p in C.DAY_NIGHT_PHASES}
    check("day starts at about half of all runs", frac["day"] >= 0.45,
          f"frac={frac}")
    for p in ("dusk", "night", "dawn"):
        check(f"{p} starts at about a sixth of runs", 0.08 <= frac[p] <= 0.28,
              f"{p} frac={frac[p]}")

    # --- a fresh world starts on the drawn phase ---------------------------
    g = make_game()
    g.pipes.rng = random.Random(1234)     # first draw lands on "dawn"
    g._reset_world()
    check("world start offset follows the draw",
          g.sky_cycle.start_offset == 3, f"offset={g.sky_cycle.start_offset}")
    check("start phase matches pick_start_phase",
          C.DAY_NIGHT_PHASES[g.sky_cycle.start_offset]
          == pick_start_phase(random.Random(1234)))

    # --- the cycle continues from the start phase --------------------------
    cyc = SkyCycle("night")
    check("night start offset is 2", cyc.start_offset == 2)
    cyc.update(10.0, 10)
    check("phase advances one step from the start", cyc._phase == "dawn",
          f"phase={cyc._phase}")
    cyc.update(10.0, 40)
    check("phase wraps back through the cycle", cyc._phase == "night",
          f"phase={cyc._phase}")


def test_juice() -> None:
    print("juice: particles / hit-stop / shake")
    g = make_game()
    start_playing(g)
    g.particles.clear()
    g.action()
    check("flap spawns a puff", g.particles.count > 0)
    g.pipes.coins.append(Coin(C.BIRD_X, g.bird.y))
    g.update(1 / 120)
    check("coin pickup sparkles", g.particles.count > 4,
          f"count={g.particles.count}")
    check("coin counted", g.profile["coins"] == 1)

    n = g.particles.count
    g.bird.vy = 300.0
    g.bird.y = C.GROUND_Y - C.BIRD_HITBOX_R - 1.0
    g.update(1 / 120)
    check("death triggers hit-stop", g.hit_stop > 0.0)
    check("death triggers shake", g.shake > 0.0)
    check("death bursts feathers", g.particles.count > n + 8,
          f"count={g.particles.count}")
    g.draw()  # exercises the shake presentation path

    timer = g.death_timer
    for _ in range(6):
        g.update(1 / 120)
    check("hit-stop freezes the death timer", g.death_timer == timer,
          f"timer={g.death_timer}")
    for _ in range(240):  # 2 simulated seconds
        g.update(1 / 120)
    check("game over within 2s after hit-stop", g.state is State.GAME_OVER,
          f"state={g.state}")
    g.action()  # GAME_OVER -> READY
    check("restart clears particles", g.particles.count == 0)


def test_coin_visible() -> None:
    print("coin visibility (regression: in-world sprite)")
    g = make_game()
    g.pipes.rng = random.Random(7)   # the run starts on "day" (no tint)
    start_playing(g)
    g.pipes.coins.append(Coin(84.0, 100.0))
    g.update(1 / 120)
    g.draw()
    coin_px = (art.COIN, art.COIN_RIM, art.COIN_SHINE)
    found = any(g.canvas.get_at((xx, yy))[:3] in coin_px
                for yy in range(96, 105) for xx in range(80, 89))
    check("coin sprite renders in-world", found)


def _skin_line_whites(surface) -> set:
    """White text pixels of the menu SKIN line band (y 158..169)."""
    return _band_whites(surface, 158, 170)


def _check_skin_line(canvas, text: str, name: str) -> None:
    """The SKIN line band on ``canvas`` must match ``text`` rendered by the
    game's own font, pixel for pixel."""
    scratch = pygame.Surface((C.VIRT_W, C.VIRT_H), pygame.SRCALPHA)
    art.draw_text(scratch, text, 1, (C.VIRT_W / 2, 164),
                  art.TEXT_WHITE, art.TEXT_BLACK, 1)
    expected = _skin_line_whites(scratch)
    actual = _skin_line_whites(canvas)
    check(name, bool(expected) and actual == expected,
          f"expected={len(expected)} actual={len(actual)}")


def test_skins() -> None:
    print("skins: preview / buying / persistence")
    g = make_game()
    check("default skin is classic", g.profile["skin"] == "classic")
    check("classic is owned", g.profile["owned"] == ["classic"])

    # Preview: with 0 coins the unaffordable skin must stay selected,
    # repaint the bird, and show a NEED notice - no revert.
    g._handle_key(pygame.K_DOWN)
    check("unaffordable skin previews without reverting",
          g.profile["skin"] == "shadow", f"skin={g.profile['skin']}")
    check("preview does not buy the skin",
          g.profile["owned"] == ["classic"], f"owned={g.profile['owned']}")
    body = g.bird_frames[1].get_at((6, 5))[:3]
    check("preview repaints the bird in skin colours", body == (64, 60, 78),
          f"colour={body}")
    check("empty wallet shows a NEED notice",
          g.skin_notice == "NEED 25 COINS", f"notice={g.skin_notice!r}")

    g.time = 0.0
    g.draw()  # the notice is still active - it must actually render
    reds = sum(1 for bx in range(34, 110) for by in range(170, 179)
               if g.canvas.get_at((bx, by))[:3] == art.TEXT_RED)
    check("NEED notice renders on menu", reds > 20, f"red pixels={reds}")

    # The SKIN line must show the cost marker while the skin is unowned.
    _check_skin_line(g.canvas, "SKIN: SHADOW (25)",
                     "unowned SKIN line shows cost marker")

    # Persistence: the previewed unowned skin is written to the save file,
    # but validate_profile drops unowned selections on load.
    g._save_profile()
    import json
    saved = json.loads(Path(C.BEST_SCORE_FILE).read_text())
    check("previewed skin written to save file",
          saved.get("skin") == "shadow" and saved.get("owned") == ["classic"],
          f"file={saved}")
    g2 = Game()  # same temp save file still pointed at by make_game()
    check("unowned selection resets on reload", g2.profile["skin"] == "classic",
          f"skin={g2.profile['skin']}")

    # Back onto an owned skin: plain preview, no cost marker.
    g._cycle_skin(-1)
    check("owned skin previews plainly", g.profile["skin"] == "classic",
          f"skin={g.profile['skin']}")
    g.time = 0.0
    g.draw()
    _check_skin_line(g.canvas, "SKIN: CLASSIC",
                     "owned SKIN line shows no cost")

    # An affordable unowned skin auto-buys on landing.
    g.profile["coins"] = 60
    blips = []
    g.audio.play_blip = lambda: blips.append(True)
    g._cycle_skin(1)
    check("affordable skin auto-buys",
          g.profile["skin"] == "shadow" and "shadow" in g.profile["owned"],
          f"skin={g.profile['skin']}")
    check("purchase deducts coins", g.profile["coins"] == 35,
          f"coins={g.profile['coins']}")
    check("purchase plays the menu blip", len(blips) == 1,
          f"blips={len(blips)}")

    # The bird frames must be repainted with the skin's palette.
    body = g.bird_frames[1].get_at((6, 5))[:3]
    check("bird renders in skin colours", body == (64, 60, 78),
          f"colour={body}")

    g._save_profile()
    saved = json.loads(Path(C.BEST_SCORE_FILE).read_text())
    check("skin persisted",
          saved.get("skin") == "shadow" and saved.get("owned") == ["classic", "shadow"],
          f"file={saved}")
    g3 = Game()  # same temp save file still pointed at by make_game()
    check("skin restored on load", g3.profile["skin"] == "shadow")
    g.draw()  # menu renders the SKIN line without crashing


def test_leaderboard() -> None:
    print("leaderboard: migration / recording / rendering")
    import datetime
    import json

    today = datetime.date.today().strftime(skins.DATE_FORMAT)

    # A legacy best-only save migrates into the table when the game loads.
    tmp = Path(tempfile.mkdtemp(prefix="flappy_lb_"))
    C.BEST_SCORE_FILE = tmp / "best_score.json"
    legacy = {"best": 5, "mode": "normal", "coins": 0, "owned": ["classic"],
              "skin": "classic", "volume": 1.0, "brightness": 1.0}
    Path(C.BEST_SCORE_FILE).write_text(json.dumps(legacy))
    g = Game()
    check("legacy best migrates into the table",
          g.profile["scores"] == [{"score": 5, "date": today,
                                   "mode": "normal"}],
          f"scores={g.profile['scores']}")
    check("migrated best drives g.best", g.best == 5, f"best={g.best}")

    # A 9-point run beats it: rank 1, NEW, persisted with today's date.
    start_playing(g)
    g.score = 9
    pair = PipePair(C.BIRD_X + 8.0, g.bird.y - 220.0)
    g.pipes.pairs.append(pair)
    g.update(1 / 120)
    for _ in range(240):  # 2 simulated seconds: DYING -> GAME_OVER, panel in
        g.update(1 / 120)
    check("death reaches game over", g.state is State.GAME_OVER,
          f"state={g.state}")
    check("new best gets rank 1", g.last_rank == 1 and g.new_best,
          f"rank={g.last_rank} new_best={g.new_best}")
    saved = json.loads(Path(C.BEST_SCORE_FILE).read_text())
    check("dated entry persisted on top",
          saved["scores"][0] == {"score": 9, "date": today, "mode": "normal"}
          and saved["scores"][1]["score"] == 5,
          f"scores={saved.get('scores')}")
    check("derived best kept in sync", saved.get("best") == 9,
          f"file={saved}")

    # The scorecard highlights the new entry: RANK #1 + NEW on the panel.
    # The panel fill equals TEXT_WHITE, so compare the black shadow pixels
    # of the rank line (inside the panel, away from border and shading).
    g.draw()
    scratch = pygame.Surface((C.VIRT_W, C.VIRT_H), pygame.SRCALPHA)
    art.draw_text(scratch, "RANK #1", 1, (22 + (7 * 6 - 1) / 2, 149),
                  art.TEXT_WHITE, art.TEXT_BLACK, 1)
    expected = _band_colours(scratch, 146, 154, art.TEXT_BLACK, 16, 129)
    actual = _band_colours(g.canvas, 146, 154, art.TEXT_BLACK, 16, 129)
    check("RANK #1 renders on the scorecard",
          bool(expected) and actual == expected,
          f"expected={len(expected)} actual={len(actual)}")
    art.draw_text(scratch, "NEW", 1, (110, 149),
                  art.TEXT_RED, art.TEXT_WHITE, 1)
    expected_red = _band_colours(scratch, 146, 154, art.TEXT_RED, 95, 129)
    actual_red = _band_colours(g.canvas, 146, 154, art.TEXT_RED, 95, 129)
    check("NEW marker renders on the scorecard",
          bool(expected_red) and actual_red == expected_red,
          f"expected={len(expected_red)} actual={len(actual_red)}")

    # The menu renders every saved row pixel-for-pixel.
    g2 = make_game()
    g2.profile["scores"] = [
        {"score": 9, "date": "2026-01-02", "mode": "normal"},
        {"score": 5, "date": "2026-01-03", "mode": "normal"},
    ]
    g2.time = 0.0
    g2.draw()
    for i, entry in enumerate(g2.profile["scores"]):
        row = f"{i + 1:>2} {entry['score']:>3} {entry['date']}"
        _check_menu_row(g2.canvas, row, 82 + 8 * i,
                        f"leaderboard row {i + 1} renders")

    # A run that misses the table shows no rank line, just the best score.
    g3 = make_game()
    g3.profile["scores"] = [
        {"score": 50, "date": "2026-01-01", "mode": "normal"},
        {"score": 40, "date": "2026-01-02", "mode": "normal"},
    ]
    g3.best = 50
    g3.last_rank = None
    g3.new_best = False
    g3.score = 3
    g3.panel_t = 1.0
    g3.state = State.GAME_OVER
    g3.draw()
    best_whites = _band_colours(g3.canvas, 146, 154, art.TEXT_BLACK,
                                16, 129)
    scratch2 = pygame.Surface((C.VIRT_W, C.VIRT_H), pygame.SRCALPHA)
    art.draw_text(scratch2, "BEST 50", 1, (72, 149),
                  art.TEXT_WHITE, art.TEXT_BLACK, 1)
    check("missed run shows the best score instead",
          best_whites == _band_colours(scratch2, 146, 154,
                                       art.TEXT_BLACK, 16, 129),
          f"actual={len(best_whites)}")


def test_stats() -> None:
    print("stats: counters / persistence / career view")
    import datetime
    import json

    # Deterministic counters: a tight gap is a near miss, a wide one is not.
    g = make_game()
    g.pipes.rng = random.Random(7)
    start_playing(g)
    g.bird.vy = 0.0
    g.pipes.pairs = [PipePair(C.BIRD_X - 1.0, g.bird.y, 30.0)]
    g.update(1 / 120)
    stats = g.profile["stats"]
    check("passed pipe counted", stats["pipes"] == 1, f"stats={stats}")
    check("tight gap counts a near miss", stats["near_misses"] == 1,
          f"stats={stats}")
    check("playtime accumulates", stats["playtime"] > 0, f"stats={stats}")

    g.pipes.pairs = [PipePair(C.BIRD_X - 1.0, g.bird.y, 120.0)]
    g.update(1 / 120)
    check("second pipe counted", stats["pipes"] == 2, f"stats={stats}")
    check("wide gap is not a near miss", stats["near_misses"] == 1,
          f"stats={stats}")

    playtime = stats["playtime"]
    g.paused = True
    g.update(1 / 120)
    check("paused playtime frozen", stats["playtime"] == playtime,
          f"playtime={stats['playtime']}")
    g.paused = False

    # Persistence round-trip through the save file.
    g._save_profile()
    saved = json.loads(Path(C.BEST_SCORE_FILE).read_text())
    check("stats persisted",
          saved["stats"]["pipes"] == 2 and saved["stats"]["near_misses"] == 1
          and saved["stats"]["playtime"] > 0
          and saved["stats"]["first_flight"] is None,
          f"file={saved.get('stats')}")
    g2 = Game()  # same temp save file still pointed at by make_game()
    check("stats restored on load", g2.profile["stats"] == stats,
          f"stats={g2.profile['stats']}")

    # The first completed run logs once and announces itself on the menu.
    g3 = make_game()
    start_playing(g3)
    g3.bird.vy = 300.0
    g3.bird.y = C.GROUND_Y - C.BIRD_HITBOX_R - 1.0
    g3.update(1 / 120)
    today = datetime.date.today().strftime(skins.DATE_FORMAT)
    check("first run records first flight",
          g3.profile["stats"]["first_flight"] == today,
          f"stats={g3.profile['stats']}")
    for _ in range(240):
        g3.update(1 / 120)
    g3._enter_menu()
    check("first flight announced on menu",
          g3.skin_notice == "FIRST FLIGHT LOGGED",
          f"notice={g3.skin_notice!r}")

    g3.time += 3.0
    g3.update(1 / 120)  # the notice expires
    check("first flight notice expires", g3.skin_notice == "",
          f"notice={g3.skin_notice!r}")
    start_playing(g3)
    g3.bird.vy = 300.0
    g3.bird.y = C.GROUND_Y - C.BIRD_HITBOX_R - 1.0
    g3.update(1 / 120)
    check("first flight date not rewritten",
          g3.profile["stats"]["first_flight"] == today,
          f"stats={g3.profile['stats']}")
    g3._enter_menu()
    check("second run does not re-announce", g3.skin_notice == "",
          f"notice={g3.skin_notice!r}")

    # Career view: S opens it, four stats render, ESC closes it.
    g4 = make_game()
    g4.profile["stats"] = {"pipes": 12, "playtime": 3456.0,
                           "near_misses": 7, "first_flight": "2026-01-02"}
    g4._handle_key(pygame.K_s)
    check("S opens the career stats view", g4.state is State.STATS,
          f"state={g4.state}")
    g4.time = 0.0
    g4.draw()
    scratch = pygame.Surface((C.VIRT_W, C.VIRT_H), pygame.SRCALPHA)
    art.draw_text(scratch, "CAREER STATS", 2, (C.VIRT_W / 2, 62),
                  art.TEXT_WHITE, art.TEXT_BLACK, 1)
    check("stats title renders",
          bool(_band_whites(scratch, 55, 70))
          and _band_whites(g4.canvas, 55, 70) == _band_whites(scratch, 55, 70),
          f"expected={len(_band_whites(scratch, 55, 70))} "
          f"actual={len(_band_whites(g4.canvas, 55, 70))}")
    _check_overlay_line(g4.canvas, "PIPES PASSED 12", 100,
                        "pipes stat renders")
    _check_overlay_line(g4.canvas, "PLAYTIME 3456S", 116,
                        "playtime stat renders")
    _check_overlay_line(g4.canvas, "NEAR MISSES 7", 132,
                        "near miss stat renders")
    _check_overlay_line(g4.canvas, "FIRST FLIGHT 2026-01-02", 148,
                        "first flight stat renders")
    art.draw_text(scratch, "ESC - BACK", 1, (C.VIRT_W / 2, 170),
                  art.TEXT_GRAY, art.TEXT_BLACK, 1)
    check("stats back hint renders",
          _band_colours(g4.canvas, 167, 175, art.TEXT_GRAY, 0, C.VIRT_W)
          == _band_colours(scratch, 167, 175, art.TEXT_GRAY, 0, C.VIRT_W),
          "")
    g4._handle_key(pygame.K_ESCAPE)
    check("ESC closes the career stats view", g4.state is State.MENU,
          f"state={g4.state}")

    # Discoverability: the menu hint advertises the stats key.
    g5 = make_game()
    g5.time = 0.0
    g5.draw()
    hint = pygame.Surface((C.VIRT_W, C.VIRT_H), pygame.SRCALPHA)
    art.draw_text(hint, "S-STATS LR-MODE UD-SKIN", 1, (C.VIRT_W / 2, 174),
                  art.TEXT_GRAY, art.TEXT_BLACK, 1)
    check("menu hint advertises the stats view",
          _band_colours(g5.canvas, 171, 179, art.TEXT_GRAY, 0, C.VIRT_W)
          == _band_colours(hint, 171, 179, art.TEXT_GRAY, 0, C.VIRT_W),
          "")


def test_music_chill() -> None:
    print("music: calm mix (regression)")
    g = make_game()
    data = g.audio._music_data
    if data is None:
        check("music available", False)
        return
    import array
    import io
    import wave
    with wave.open(io.BytesIO(data)) as w:
        raw = w.readframes(w.getnframes())
    samples = array.array("h")
    samples.frombytes(raw)
    peak = max(abs(s) for s in samples)
    rms = (sum(s * s for s in samples) / len(samples)) ** 0.5
    # The irritating mix was dense and loud: rms 1636, peak/rms 6.6.
    # A chill arrangement is sparser (higher crest factor) and quieter.
    check("music is a calm mix", rms < 1250 and peak / rms > 7.0,
          f"rms={rms:.0f} crest={peak / rms:.2f}")


def test_bot_plays() -> None:
    print("bot play (60 simulated seconds)")
    g = make_game()
    start_playing(g)
    dt = 1 / 120
    max_score = 0
    deaths = 0
    steps = int(60 / dt)
    for _ in range(steps):
        if g.state is State.GAME_OVER:
            deaths += 1
            g.action()   # -> READY
            g.action()   # -> PLAYING
            continue
        if g.state is State.PLAYING:
            # Aim at the pipe that can still physically hit the bird: a pipe
            # keeps overlapping the bird for a while even after it has been
            # scored (its 40 px body vs. the bird's fixed x).  If none can
            # hit us any more, aim at the next pipe ahead.  The safe band for
            # the bird's centre is gap_center +/- 20 px (gap 52, hitbox 6),
            # so flap at +12 to stay inside it.
            threat = [p for p in g.pipes.pairs
                      if p.x + C.PIPE_W / 2 > C.BIRD_X - C.BIRD_HITBOX_R]
            ahead = [p for p in g.pipes.pairs if p.x > C.BIRD_X]
            candidates = sorted(threat or ahead, key=lambda p: p.x)
            target = candidates[0].gap_center if candidates else None
            if target is not None and g.bird.y > target + 12.0:
                g.bird.flap()
        # Update in *every* state so DYING can progress to GAME_OVER.
        g.update(dt)
        max_score = max(max_score, g.score)
    check("bot scored at least 3 points", max_score >= 3,
          f"max_score={max_score}")
    check("bot survived a reasonable run", deaths <= 12,
          f"deaths={deaths}")


def main() -> int:
    pygame.quit()  # make sure we start from a clean slate
    g = make_game()
    try:
        start_playing(g)
        check("menu -> ready -> playing flow", g.state is State.PLAYING)
        test_bird_physics(g)
        test_scoring(g)
        test_death_and_restart()
        g2 = make_game()
        test_pause_and_mute(g2)
        test_audio_assets(g2)
        test_pause_settings()
        test_soft_cues()
        g3 = make_game()
        test_rendering(g3)
        test_difficulty_modes()
        test_day_night()
        test_day_night_start()
        test_juice()
        test_coin_visible()
        test_skins()
        test_leaderboard()
        test_stats()
        test_music_chill()
        test_bot_plays()
    finally:
        pygame.quit()

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S): {', '.join(FAILURES)}")
        return 1
    print("All smoke tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())