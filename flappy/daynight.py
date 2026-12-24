"""Score-driven sky phase cycle (day -> dusk -> night -> dawn).

The sky, the night-star visibility and the world tint all converge toward
the targets of the phase that the current score selects.  Phase changes
re-base an eased blend, so switching phases mid-transition stays smooth in
both directions.  A run starts on a weighted-random phase (day most often);
the cycle then advances from that start exactly as before.
"""
from __future__ import annotations

from random import Random
from typing import Tuple

from . import constants as C


def phase_for_score(score: int, offset: int = 0) -> str:
    """Phase name for ``score``; cycles every ``DAY_NIGHT_PERIOD`` points.

    ``offset`` shifts the cycle so a run can start on any phase.
    """
    phases = C.DAY_NIGHT_PHASES
    return phases[(max(score, 0) // C.DAY_NIGHT_PERIOD + offset)
                  % len(phases)]


def pick_start_phase(rng: Random) -> str:
    """Weighted-random start phase; see ``START_PHASE_WEIGHTS``."""
    roll = rng.random()
    acc = 0.0
    for phase, weight in zip(C.DAY_NIGHT_PHASES, C.START_PHASE_WEIGHTS):
        acc += weight
        if roll < acc:
            return phase
    return C.DAY_NIGHT_PHASES[-1]


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _lerp_color(a: Tuple[int, int, int], b: Tuple[int, int, int],
                t: float) -> Tuple[int, int, int]:
    return tuple(int(round(_lerp(x, y, t))) for x, y in zip(a, b))


class SkyCycle:
    """Tracks the day/night visuals for a run's score."""

    def __init__(self, start_phase: str = C.DAY_NIGHT_PHASES[0]) -> None:
        self.start_offset = C.DAY_NIGHT_PHASES.index(start_phase)
        self.sky: Tuple[int, int, int] = C.PHASE_SKY[start_phase]
        self.night = 1.0 if start_phase == "night" else 0.0
        self.tint: Tuple[int, int, int] = C.PHASE_TINT[start_phase][0]
        self.tint_alpha = C.PHASE_TINT[start_phase][1]
        self._phase = phase_for_score(0, self.start_offset)
        self._blend = 1.0
        self._from_sky = self.sky
        self._from_night = self.night
        self._from_tint = self.tint
        self._from_alpha = self.tint_alpha

    def update(self, dt: float, score: int) -> None:
        phase = phase_for_score(score, self.start_offset)
        if phase != self._phase:
            self._phase = phase
            self._from_sky = self.sky
            self._from_night = self.night
            self._from_tint = self.tint
            self._from_alpha = self.tint_alpha
            self._blend = 0.0
        self._blend = min(1.0, self._blend + dt / C.DAY_NIGHT_BLEND)
        t = self._blend
        self.sky = _lerp_color(self._from_sky, C.PHASE_SKY[phase], t)
        self.night = _lerp(self._from_night,
                           1.0 if phase == "night" else 0.0, t)
        color, alpha = C.PHASE_TINT[phase]
        self.tint = _lerp_color(self._from_tint, color, t)
        self.tint_alpha = int(round(_lerp(self._from_alpha, alpha, t)))
