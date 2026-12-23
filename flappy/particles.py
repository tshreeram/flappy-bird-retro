"""Lightweight solid-colour particle system for the retro Flappy Bird clone.

Particles are simple squares drawn without alpha blending (the game canvas
is a non-alpha surface): feather bursts on death, sparkles on coin pickup
and puffs on flap.  All coordinates are *virtual* pixels (see
:mod:`flappy.constants`).
"""
from __future__ import annotations

import math
import random
from typing import Any

import pygame

from . import art

#: Hard cap on live particles; the oldest are dropped when exceeded.
MAX_PARTICLES = 300


class ParticleSystem:
    """A capped pool of short-lived solid-colour square particles."""

    def __init__(self) -> None:
        self._particles: list[dict[str, Any]] = []
        self._rng = random.Random()

    def spawn(
        self,
        x: float,
        y: float,
        n: int,
        colors: tuple[tuple[int, int, int], ...],
        *,
        speed: tuple[float, float] = (20.0, 80.0),
        life: tuple[float, float] = (0.3, 0.7),
        gravity: float = 0.0,
        size: int = 1,
        dir_angle: float | None = None,
        spread: float = 6.28318,
    ) -> None:
        """Add ``n`` particles at ``(x, y)`` with randomised motion."""
        for _ in range(max(0, n)):
            if dir_angle is None:
                angle = self._rng.uniform(0.0, math.tau)
            else:
                angle = dir_angle + self._rng.uniform(-spread / 2.0,
                                                      spread / 2.0)
            velocity = self._rng.uniform(*speed)
            ttl = self._rng.uniform(*life)
            self._particles.append({
                "x": float(round(x)),
                "y": float(round(y)),
                "vx": int(round(math.cos(angle) * velocity)),
                "vy": int(round(math.sin(angle) * velocity)),
                "life": ttl,
                "max_life": ttl,
                "gravity": float(gravity),
                "size": max(1, int(size)),
                "color": colors[self._rng.randrange(len(colors))],
            })
        excess = len(self._particles) - MAX_PARTICLES
        if excess > 0:
            del self._particles[:excess]

    def burst_feathers(self, x: float, y: float) -> None:
        """Death burst: feather debris thrown upward, then falling."""
        self.spawn(x, y, 14, (art.WHITE, art.BODY),
                   speed=(40.0, 120.0), life=(0.5, 1.0),
                   gravity=220.0, dir_angle=-math.pi / 2.0, spread=4.0)

    def burst_sparkle(self, x: float, y: float) -> None:
        """Coin-pickup sparkle."""
        self.spawn(x, y, 8, ((255, 204, 41), art.WHITE),
                   speed=(30.0, 90.0), life=(0.2, 0.45))

    def burst_puff(self, x: float, y: float) -> None:
        """Flap puff drifting left, against the scrolling world."""
        self.spawn(x, y, 4, (art.WHITE,),
                   speed=(20.0, 50.0), life=(0.15, 0.3),
                   dir_angle=math.pi, spread=1.2)

    def update(self, dt: float) -> None:
        """Integrate motion and drop expired particles."""
        alive: list[dict[str, Any]] = []
        for p in self._particles:
            p["life"] -= dt
            if p["life"] <= 0.0:
                continue
            p["x"] += p["vx"] * dt
            p["y"] += p["vy"] * dt
            p["vy"] += p["gravity"] * dt
            alive.append(p)
        self._particles = alive

    def draw(self, surface: pygame.Surface) -> None:
        """Draw every live particle as a shrinking solid square."""
        for p in self._particles:
            ratio = p["life"] / p["max_life"] if p["max_life"] > 0.0 else 1.0
            side = max(1, round(p["size"] * ratio))
            pygame.draw.rect(surface, p["color"],
                             (int(p["x"]), int(p["y"]), side, side))

    def clear(self) -> None:
        """Remove every particle."""
        self._particles.clear()

    @property
    def count(self) -> int:
        """Number of live particles."""
        return len(self._particles)
