"""Headless tests for the music state machine (ROADMAP item 10).

Covers track selection per game state (menu theme in view states, calm
gameplay loop in play), the intensity layer engaging exactly at
``constants.INTENSITY_SCORE`` and disengaging on reset, clean track
switching across MENU -> PLAYING -> GAME_OVER -> MENU (no overlap, no
stuck layer), the calm-track regression (rms/crest), and that every
track and the layer obey the volume/mute seam.  Deterministic: every
check drives the real Game with fixed timesteps.  Runs standalone:

    python tests/test_music.py
"""
from __future__ import annotations

import array
import io
import os
import sys
import tempfile
import wave
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from flappy import constants as C  # noqa: E402
from flappy.game import Game, State  # noqa: E402

FAILURES: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    status = "PASS" if cond else "FAIL"
    print(f"  [{status}] {name}" + (f" - {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def make_game() -> Game:
    """Create a game with best-score persistence pointed at a temp file."""
    tmp = Path(tempfile.mkdtemp(prefix="flappy_music_"))
    C.BEST_SCORE_FILE = tmp / "best_score.json"
    return Game()


def start_playing(g: Game) -> None:
    g.action()            # MENU -> READY
    g.action()            # READY -> PLAYING


def decode(data: bytes) -> list[int]:
    with wave.open(io.BytesIO(data)) as w:
        raw = w.readframes(w.getnframes())
    s = array.array("h")
    s.frombytes(raw)
    return list(s)


def stats(samples) -> tuple[float, float]:
    rms = (sum(v * v for v in samples) / len(samples)) ** 0.5
    peak = max(abs(v) for v in samples)
    return rms, peak / rms


def kill(g: Game) -> None:
    """Drop the bird on the ground and run the death sequence to GAME_OVER."""
    g.bird.vy = 300.0
    g.bird.y = C.GROUND_Y - C.BIRD_HITBOX_R - 1.0
    g.update(1 / 120)
    for _ in range(240):
        g.update(1 / 120)
    check("death reaches game over", g.state is State.GAME_OVER,
          f"state={g.state}")


def test_track_per_state() -> None:
    print("track selection per state")
    g = make_game()
    check("assets generated",
          g.audio.available
          and g.audio._menu_data is not None
          and g.audio._intensity_data is not None)
    check("menu theme plays on the menu",
          g.audio._track == "menu" and pygame.mixer.music.get_busy())
    g.action()            # READY
    check("menu theme persists into get-ready", g.audio._track == "menu")
    start_playing(g)
    check("gameplay track starts with the run",
          g.audio._track == "game" and pygame.mixer.music.get_busy())
    kill(g)
    check("menu theme returns on game over", g.audio._track == "menu")
    g._handle_key(pygame.K_ESCAPE)     # GAME_OVER -> MENU
    check("menu theme keeps playing on the menu", g.audio._track == "menu")


def test_intensity_boundary() -> None:
    print("intensity layer engages exactly at the constant")
    g = make_game()
    start_playing(g)
    sound = g.audio._intensity_sound

    def sounding() -> bool:
        return sound.get_num_channels() > 0

    g.score = C.INTENSITY_SCORE - 1
    g.update(1 / 120)
    check("calm below the threshold",
          not g.audio._intense and not sounding())
    g.score = C.INTENSITY_SCORE
    g.update(1 / 120)
    check("intense at the threshold",
          g.audio._intense and sounding())
    g.score = C.INTENSITY_SCORE + 5
    for _ in range(10):
        g.update(1 / 120)
    check("stays intense above the threshold",
          g.audio._intense and sounding())

    g.audio.set_intensity(False)
    check("disengages below the threshold when reset",
          not g.audio._intense and not sounding())

    g.score = C.INTENSITY_SCORE + 5
    g.update(1 / 120)
    check("re-engages after a reset", g.audio._intense and sounding())
    kill(g)
    check("layer cleared on game over",
          not g.audio._intense and not sounding())


def test_transition_sequence() -> None:
    print("MENU -> PLAYING -> GAME_OVER -> MENU switches cleanly")
    g = make_game()
    sound = g.audio._intensity_sound
    start_playing(g)
    g.score = C.INTENSITY_SCORE + 1
    g.update(1 / 120)
    check("intense during the run", g.audio._intense)
    kill(g)
    check("game over: menu track, layer stopped",
          g.audio._track == "menu"
          and sound.get_num_channels() == 0)
    g.action()            # GAME_OVER -> READY
    check("ready keeps the menu theme, no layer",
          g.audio._track == "menu" and sound.get_num_channels() == 0
          and not g.audio._intense)
    start_playing(g)
    check("a fresh run restarts the calm track",
          g.audio._track == "game" and not g.audio._intense
          and sound.get_num_channels() == 0)


def test_menu_theme_is_calm() -> None:
    print("menu theme: calm, distinct from gameplay")
    g = make_game()
    menu = decode(g.audio._menu_data)
    calm = decode(g.audio._music_data)
    check("menu loop generated", len(g.audio._menu_data) > 1000)
    rms, crest = stats(menu)
    check("menu is a calm mix", rms < 1250 and crest > 7.0,
          f"rms={rms:.0f} crest={crest:.2f}")
    check("menu is audible", max(abs(v) for v in menu) > 3000)
    check("menu differs from the gameplay track", menu != calm)


def test_intensity_mix_target() -> None:
    print("intense mix: denser than calm, still punchy")
    g = make_game()
    calm = decode(g.audio._music_data)
    layer = decode(g.audio._intensity_data)
    check("intensity layer generated", len(g.audio._intensity_data) > 1000)
    combined = [c + l for c, l in zip(calm, layer)]
    rms, crest = stats(combined)
    # Justification: calm measures rms 980; the old irritating mix was
    # rms 1636 / crest 6.6.  The intense bed must sit clearly above calm
    # but below the irritating reference, keeping transient punch.
    check("intense is denser than calm", rms > 1050, f"rms={rms:.0f}")
    check("intense stays below the irritating reference", rms < 1600,
          f"rms={rms:.0f}")
    check("intense keeps punch", crest > 5.0, f"crest={crest:.2f}")
    calm_rms, calm_crest = stats(calm)
    check("calm regression holds", calm_rms < 1250 and calm_crest > 7.0,
          f"rms={calm_rms:.0f} crest={calm_crest:.2f}")


def test_volume_seam() -> None:
    print("volume seam covers every track and the layer")
    g = make_game()
    g.audio.set_volume(0.5)
    check("layer follows the music volume (SDL quantises to 1/256)",
          abs(g.audio._intensity_sound.get_volume()
              - C.MUSIC_VOLUME * 0.5) <= 0.005,
          f"got={g.audio._intensity_sound.get_volume()}")
    mv = pygame.mixer.music.get_volume()
    check("music channel scaled (SDL quantises to 1/256)",
          abs(mv - C.MUSIC_VOLUME * 0.5) <= 0.005, f"music={mv}")
    g.audio.toggle_mute()
    check("mute drives the layer to zero",
          g.audio._intensity_sound.get_volume() == 0.0)
    g.audio.toggle_mute()
    check("unmute restores the layer volume",
          abs(g.audio._intensity_sound.get_volume()
              - C.MUSIC_VOLUME * 0.5) <= 0.005)
    g.audio.set_volume(1.0)
    check("layer is not an sfx", set(g.audio._sfx) ==
          {"flap", "score", "hit", "blip", "gameover", "coin", "powerup"})


def main() -> int:
    pygame.quit()  # make sure we start from a clean slate
    try:
        test_track_per_state()
        test_intensity_boundary()
        test_transition_sequence()
        test_menu_theme_is_calm()
        test_intensity_mix_target()
        test_volume_seam()
    finally:
        pygame.quit()

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S): {', '.join(FAILURES)}")
        return 1
    print("All music tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())