"""Headless tests for gamepad support (:mod:`flappy.gamepad`) and its
integration with the real :class:`flappy.game.Game`.

Covers the pure axes/buttons/hat -> actions mapping (dead zone included),
zero-pad headless operation, mid-run disconnect tolerance, and fake pads
driven through the real Game's update loop (flap edges, start-button pause
semantics).  No hardware is required - the SDL dummy driver reports zero
joysticks.  Runs standalone:

    python tests/test_gamepad.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from typing import Tuple

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from flappy import constants as C  # noqa: E402
from flappy.game import Game, State  # noqa: E402
from flappy.gamepad import GamepadInput, pad_actions, scan_pads  # noqa: E402

FAILURES: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    status = "PASS" if cond else "FAIL"
    print(f"  [{status}] {name}" + (f" - {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


class FakePad:
    """Duck-typed pygame joystick with settable raw inputs."""

    def __init__(self, axes=(), buttons=(), hat=(0, 0)) -> None:
        self.axes = list(axes)
        self.buttons = list(buttons)
        self.hat = tuple(hat)

    def get_numaxes(self) -> int:
        return len(self.axes)

    def get_axis(self, index: int) -> float:
        return self.axes[index]

    def get_numbuttons(self) -> int:
        return len(self.buttons)

    def get_button(self, index: int) -> int:
        return self.buttons[index]

    def get_numhats(self) -> int:
        return 1

    def get_hat(self, index: int) -> Tuple[int, int]:
        return self.hat


class BrokenPad(FakePad):
    """A pad that was unplugged mid-run: every read raises."""

    def get_axis(self, index: int) -> float:
        raise pygame.error("joystick is not currently connected")


def make_game(pad=None) -> Game:
    """Create a game with a temp best-score file and an injected pad list."""
    tmp = Path(tempfile.mkdtemp(prefix="flappy_gamepad_"))
    C.BEST_SCORE_FILE = tmp / "best_score.json"
    g = Game()
    if pad is not None:
        g.gamepad = GamepadInput(scanner=lambda: [pad])
    return g


def start_playing(g: Game) -> None:
    g.action()            # MENU -> READY
    g.action()            # READY -> PLAYING


def test_pad_actions_pure() -> None:
    print("pure mapping: pad_actions")
    check("face button 0 flaps",
          pad_actions([], [1, 0, 0, 0, 0, 0, 0, 0], (0, 0)) == {"flap"})
    check("face button 3 flaps",
          pad_actions([], [0, 0, 0, 1], (0, 0)) == {"flap"})
    check("shoulder button 5 does not flap",
          pad_actions([], [0, 0, 0, 0, 0, 1], (0, 0)) == set())
    check("xbox menu button 7 starts",
          pad_actions([], [0] * 7 + [1], (0, 0)) == {"start"})
    check("ps options button 6 starts",
          pad_actions([], [0] * 6 + [1], (0, 0)) == {"start"})
    check("dpad up flaps", pad_actions([], [], (0, 1)) == {"flap"})
    check("dpad down does not flap", pad_actions([], [], (0, -1)) == set())
    check("stick up past dead zone flaps",
          pad_actions([0.0, -0.6], [], (0, 0)) == {"flap"})
    check("stick up inside dead zone ignored",
          pad_actions([0.0, -0.2], [], (0, 0)) == set(),
          f"deadzone={C.AXIS_DEADZONE}")
    check("stick down does not flap",
          pad_actions([0.0, 0.9], [], (0, 0)) == set())
    check("empty pad yields nothing", pad_actions([], [], (0, 0)) == set())
    check("flap and start held together",
          pad_actions([], [1, 0, 0, 0, 0, 0, 0, 1], (0, 0))
          == {"flap", "start"})


def test_zero_pads() -> None:
    print("zero pads (headless)")
    check("scan_pads finds no hardware", scan_pads() == [],
          f"pads={scan_pads()}")
    gp = GamepadInput()
    check("poll with no pads is a no-op", gp.poll(C.PHYSICS_STEP) == set())
    check("repeated polls stay empty",
          all(gp.poll(C.PHYSICS_STEP) == set() for _ in range(200)))


def test_flap_edge_through_game() -> None:
    print("flap edges through the real Game")
    pad = FakePad(buttons=[0] * 8)
    g = make_game(pad)
    check("game starts on the menu", g.state is State.MENU)

    pad.buttons[0] = 1
    g.update(C.PHYSICS_STEP)
    check("face button advances menu to ready", g.state is State.READY,
          f"state={g.state.name}")

    g.update(C.PHYSICS_STEP)  # still held: no second edge
    check("holding a button does not re-trigger", g.state is State.READY,
          f"state={g.state.name}")

    pad.buttons[0] = 0
    g.update(C.PHYSICS_STEP)
    pad.buttons[0] = 1
    g.update(C.PHYSICS_STEP)
    check("release + press starts playing", g.state is State.PLAYING,
          f"state={g.state.name}")
    # The press edge flaps and the same tick applies one gravity step.
    check("starting flaps the bird",
          abs(g.bird.vy - (C.FLAP_VELOCITY + C.GRAVITY * C.PHYSICS_STEP)) < 0.01,
          f"vy={g.bird.vy}")

    pad.buttons[0] = 0
    g.update(C.PHYSICS_STEP)
    g.bird.vy = 0.0
    pad.buttons[0] = 1
    g.update(C.PHYSICS_STEP)
    check("face button flaps in play", g.bird.vy < 0, f"vy={g.bird.vy}")

    g.bird.vy = 0.0
    g.update(C.PHYSICS_STEP)  # still held: gravity only, no re-flap
    check("holding does not auto-repeat flaps", g.bird.vy > 0.0,
          f"vy={g.bird.vy}")


def test_start_button_pauses() -> None:
    print("start button mirrors the P key")
    pad = FakePad(buttons=[0] * 8)
    g = make_game(pad)
    start_playing(g)

    pad.buttons[7] = 1
    g.update(C.PHYSICS_STEP)
    check("start pauses during play", g.paused, f"paused={g.paused}")

    frozen_y = g.bird.y
    g.update(C.PHYSICS_STEP)  # paused: simulation frozen
    check("pause freezes the world", g.bird.y == frozen_y)

    pad.buttons[7] = 0
    g.update(C.PHYSICS_STEP)
    pad.buttons[7] = 1
    g.update(C.PHYSICS_STEP)
    check("start unpauses", not g.paused, f"paused={g.paused}")

    pad.buttons[7] = 0
    g.update(C.PHYSICS_STEP)
    g._enter_menu()
    pad.buttons[6] = 1
    g.update(C.PHYSICS_STEP)
    check("start pauses from the menu too", g.paused, f"paused={g.paused}")


def test_midrun_disconnect() -> None:
    print("mid-run disconnect")
    pad = FakePad(buttons=[1, 0, 0, 0, 0, 0, 0, 0])
    g = make_game(pad)
    g.update(C.PHYSICS_STEP)
    check("pad works before disconnect", g.state is State.READY,
          f"state={g.state.name}")

    # One axis so the raising get_axis is actually reached on read.
    broken = BrokenPad(axes=[0.0], buttons=[1, 0, 0, 0, 0, 0, 0, 0])
    g.gamepad = GamepadInput(scanner=lambda: [broken])
    try:
        g.update(C.PHYSICS_STEP)
        g.update(C.PHYSICS_STEP)
        raised = ""
    except Exception as exc:  # noqa: BLE001
        raised = repr(exc)
    check("reading a vanished pad does not raise", not raised, raised)
    check("game survives the disconnect", g.state is State.READY,
          f"state={g.state.name}")

    g.gamepad = GamepadInput(scanner=lambda: [])
    g.update(C.PHYSICS_STEP)
    check("zero-pad rescan is harmless", g.state is State.READY)


def main() -> int:
    pygame.display.init()
    try:
        test_pad_actions_pure()
        test_zero_pads()
        test_flap_edge_through_game()
        test_start_button_pauses()
        test_midrun_disconnect()
    finally:
        pygame.quit()

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S): {', '.join(FAILURES)}")
        return 1
    print("All gamepad tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())