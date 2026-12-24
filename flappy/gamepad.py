"""Gamepad support: scanning, pure input mapping and edge-detected polling.

The pure :func:`pad_actions` mapping (axes + buttons + hat -> held logical
actions) is testable without hardware; :class:`GamepadInput` wraps it with
joystick scanning, a stick dead zone, and graceful handling of zero pads
and mid-run disconnects.  The two logical actions are:

* ``flap``  - face buttons 0-3, D-pad up, or stick up: flap / advance the UI
* ``start`` - the start / options / menu button: same semantics as the P key
"""
from __future__ import annotations

from typing import Any, Callable, List, Sequence, Set, Tuple

import pygame

from . import constants as C

#: Face buttons that count as flap (0-3 on every common layout).
FLAP_BUTTONS = (0, 1, 2, 3)

#: Start-family buttons: PS Options (6), Xbox menu (7), PS5/Switch "+" (9).
START_BUTTONS = (6, 7, 9)


def pad_actions(axes: Sequence[float], buttons: Sequence[int],
                hat: Tuple[int, int]) -> Set[str]:
    """Map one pad's raw inputs to the logical actions held right now.

    ``buttons[i]`` is truthy while button ``i`` is pressed; ``hat`` follows
    the pygame convention where ``(0, 1)`` is D-pad up; stick axes follow
    the SDL convention where negative y is up.  Axis values within
    ``C.AXIS_DEADZONE`` of centre do not count.
    """
    held: Set[str] = set()
    if any(buttons[i] for i in FLAP_BUTTONS if i < len(buttons)):
        held.add("flap")
    if any(buttons[i] for i in START_BUTTONS if i < len(buttons)):
        held.add("start")
    if hat == (0, 1):  # D-pad up
        held.add("flap")
    if len(axes) > 1 and axes[1] < -C.AXIS_DEADZONE:  # stick up
        held.add("flap")
    return held


def scan_pads() -> List[Any]:
    """Return the currently connected, initialised joysticks (may be empty)."""
    pads: List[Any] = []
    try:
        if not pygame.joystick.get_init():
            pygame.joystick.init()
        for index in range(pygame.joystick.get_count()):
            try:
                pad = pygame.joystick.Joystick(index)
                pad.init()
                pads.append(pad)
            except pygame.error:
                continue
    except pygame.error:
        return []
    return pads


class GamepadInput:
    """Polls gamepads and reports logical actions on the press edge.

    ``scanner`` is injectable for tests; it defaults to :func:`scan_pads`.
    Pads are re-scanned every ``RESCAN_INTERVAL`` seconds so unplugging and
    re-plugging mid-run is handled; a pad that vanishes between scans is
    read defensively and simply contributes nothing until the next scan.
    """

    RESCAN_INTERVAL = 0.5  # seconds between joystick re-scans

    def __init__(self, scanner: Callable[[], List[Any]] = scan_pads) -> None:
        self._scanner = scanner
        self._pads: List[Any] = []
        self._prev: Set[str] = set()
        self._rescan_t = 0.0  # the first poll scans immediately

    def poll(self, dt: float) -> Set[str]:
        """Return the logical actions pressed since the previous poll."""
        self._rescan_t -= dt
        if self._rescan_t <= 0.0:
            self._rescan_t = self.RESCAN_INTERVAL
            self._pads = self._scanner()
        held = self._held()
        fresh = held - self._prev
        self._prev = held
        return fresh

    def _held(self) -> Set[str]:
        held: Set[str] = set()
        for pad in self._pads:
            try:
                held |= pad_actions(
                    [pad.get_axis(i) for i in range(pad.get_numaxes())],
                    [pad.get_button(i)
                     for i in range(pad.get_numbuttons())],
                    pad.get_hat(0) if pad.get_numhats() else (0, 0))
            except pygame.error:
                continue  # unplugged mid-run; the next scan drops it
        return held