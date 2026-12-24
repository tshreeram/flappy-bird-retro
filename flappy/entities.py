"""Game entities: bird, pipes, ground and parallax scenery.

All entities operate in virtual-pixel coordinates (see
:mod:`flappy.constants`) and expose ``update(dt)`` / ``draw(surface)``
methods so the game loop stays a thin state machine.
"""
from __future__ import annotations

import math
import random
from typing import List, Tuple

import pygame

from . import art
from . import constants as C


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def circle_rect_collides(cx: float, cy: float, r: float,
                         rect: pygame.Rect) -> bool:
    """Circle-vs-axis-aligned-rectangle overlap test."""
    nx = max(rect.left, min(cx, rect.right))
    ny = max(rect.top, min(cy, rect.bottom))
    return (cx - nx) ** 2 + (cy - ny) ** 2 < r * r


# --------------------------------------------------------------------------
# Bird
# --------------------------------------------------------------------------

class Bird:
    """The player character: gravity, flap impulse, rotation, animation."""

    def __init__(self) -> None:
        self.x = float(C.BIRD_X)
        self.y = float(C.START_Y)
        self.vy = 0.0
        self.angle = 0.0          # degrees; positive = nose down
        self.anim_t = 0.0         # wing animation clock

    def flap(self) -> None:
        self.vy = C.FLAP_VELOCITY

    def update(self, dt: float) -> None:
        """Normal gameplay physics with velocity-based rotation."""
        self.vy = min(self.vy + C.GRAVITY * dt, C.MAX_FALL_SPEED)
        self.y += self.vy * dt
        self.anim_t += dt

        if self.vy < -40.0:
            target = -30.0                    # climbing
        elif self.vy > 200.0:
            target = min(90.0, 30.0 + (self.vy - 200.0) * 0.35)  # nose dive
        else:
            target = 0.0
        self.angle += (target - self.angle) * min(1.0, dt * 12.0)

    def update_dying(self, dt: float) -> None:
        """Death fall: stronger gravity, nose-down, bounces on the ground."""
        self.vy = min(self.vy + C.GRAVITY * 1.2 * dt, C.MAX_FALL_SPEED)
        self.y += self.vy * dt
        self.angle += (90.0 - self.angle) * min(1.0, dt * 8.0)
        if self.y + C.BIRD_H / 2.0 >= C.GROUND_Y:
            self.y = C.GROUND_Y - C.BIRD_H / 2.0
            if self.vy > 50.0:
                self.vy = -self.vy * 0.28     # small bounce
            else:
                self.vy = 0.0

    @property
    def hitbox(self) -> Tuple[float, float, float]:
        return self.x, self.y, C.BIRD_HITBOX_R

    def draw(self, surface: pygame.Surface,
             frames: List[pygame.Surface],
             angle: float | None = None,
             frame: int | None = None) -> None:
        """Draw the bird (rotated to match its velocity)."""
        if frame is None:
            seq = (1, 0, 2, 1)                # up -> mid -> down -> mid
            frame = seq[int(self.anim_t * 10.0) % 4]
        if angle is None:
            angle = self.angle
        img = pygame.transform.rotate(frames[frame], -angle)
        surface.blit(img, img.get_rect(center=(int(self.x), int(self.y))))


# --------------------------------------------------------------------------
# Pipes
# --------------------------------------------------------------------------

class PipePair:
    """A top + bottom pipe pair with a randomised gap position."""

    def __init__(self, x: float, gap_center: float,
                 gap: float | None = None, oscillate: bool = False,
                 phase: float = 0.0) -> None:
        self.x = x
        self.gap_center = gap_center
        self.gap = C.PIPE_GAP if gap is None else float(gap)
        self.scored = False
        self.oscillating = oscillate
        self.osc_t = 0.0
        self.osc_phase = phase
        self.base_center = gap_center
        self._cap_w = int(C.PIPE_W) + 2 * int(C.PIPE_CAP_OVER)
        # Oscillating pairs get taller pre-rendered pipes so the gap can
        # drift both ways without re-rendering: the top pipe grows by the
        # amplitude (its cap blits above the screen edge when shortened)
        # and the bottom pipe grows by the amplitude too (any overflow
        # below GROUND_Y is covered by the ground drawn after the pipes).
        extra = C.OSC_AMPLITUDE if oscillate else 0.0
        self._top = art.make_pipe_top(gap_center - self.gap / 2.0 + extra)
        self._bottom = art.make_pipe_bottom(gap_center + self.gap / 2.0
                                            - extra)

    def update(self, dt: float, speed: float | None = None) -> None:
        self.x -= (C.PIPE_SPEED if speed is None else speed) * dt
        if self.oscillating:
            self.osc_t += dt
            lo = C.PIPE_GAP_MARGIN + self.gap / 2.0
            hi = C.GROUND_Y - C.PIPE_GAP_MARGIN - self.gap / 2.0
            centre = (self.base_center
                      + C.OSC_AMPLITUDE
                      * math.sin(C.OSC_OMEGA * self.osc_t + self.osc_phase))
            self.gap_center = min(hi, max(lo, centre))

    @property
    def offscreen(self) -> bool:
        return self.x < -C.PIPE_W

    def body_rects(self) -> List[pygame.Rect]:
        """Collision rectangles (body width only - the caps are forgiving)."""
        x0 = int(round(self.x)) - int(C.PIPE_W // 2)
        gap_top = int(self.gap_center - self.gap / 2.0)
        gap_bottom = int(self.gap_center + self.gap / 2.0)
        return [
            pygame.Rect(x0, 0, int(C.PIPE_W), gap_top),
            pygame.Rect(x0, gap_bottom, int(C.PIPE_W), C.GROUND_Y - gap_bottom),
        ]

    def draw(self, surface: pygame.Surface) -> None:
        bx = int(round(self.x)) - self._cap_w // 2
        gap_bottom = int(self.gap_center + self.gap / 2.0)
        if self.oscillating:
            # Blit the taller top pipe so its cap bottom sits on the live
            # gap top; the surplus body clips above the screen edge.
            gap_top = int(self.gap_center - self.gap / 2.0)
            surface.blit(self._top, (bx, gap_top - self._top.get_height()))
        else:
            surface.blit(self._top, (bx, 0))
        surface.blit(self._bottom, (bx, gap_bottom))


class Coin:
    """Collectible coin floating in the middle of a pipe gap."""

    def __init__(self, x: float, y: float) -> None:
        self.x = x
        self.y = y
        self.collected = False

    def collides_with(self, cx: float, cy: float, r: float) -> bool:
        dx = self.x - cx
        dy = self.y - cy
        return dx * dx + dy * dy < (r + C.COIN_R) ** 2

    def draw(self, surface: pygame.Surface, sprite: pygame.Surface) -> None:
        surface.blit(sprite, (int(self.x) - 4, int(self.y) - 4))


class PowerUp:
    """Collectible power-up floating in the middle of a pipe gap.

    Spawns exclusively with coins (a pair carries one or the other, never
    both); ``kind`` indexes :data:`constants.POWERUP_KINDS`.
    """

    def __init__(self, x: float, y: float, kind: str) -> None:
        self.x = x
        self.y = y
        self.kind = kind
        self.collected = False

    def collides_with(self, cx: float, cy: float, r: float) -> bool:
        dx = self.x - cx
        dy = self.y - cy
        return dx * dx + dy * dy < (r + C.COIN_R) ** 2

    def draw(self, surface: pygame.Surface, sprite: pygame.Surface) -> None:
        surface.blit(sprite, (int(self.x) - 4, int(self.y) - 4))


class PipeManager:
    """Spawns, scrolls, scores and culls pipe pairs."""

    def __init__(self, difficulty: str = C.DEFAULT_DIFFICULTY) -> None:
        self.pairs: List[PipePair] = []
        self.coins: List[Coin] = []
        self.coins_spawned = 0
        self.powerups: List[PowerUp] = []
        self.powerups_spawned = 0
        self.rng = random.Random()
        self._score = 0
        self.speed = C.PIPE_SPEED      # current scroll speed, px / s
        self.gap = C.PIPE_GAP          # current gap size, px
        self.set_difficulty(difficulty)

    def set_difficulty(self, name: str) -> None:
        """Select a preset; speed / gap are recomputed on the next update."""
        self.difficulty = (name if name in C.DIFFICULTIES
                           else C.DEFAULT_DIFFICULTY)
        self._apply(self._score)

    def _apply(self, score: int) -> None:
        d = C.DIFFICULTIES[self.difficulty]
        self._score = score
        self.speed = min(d["speed_max"], d["speed0"] + d["speed_ramp"] * score)
        self.gap = max(d["gap_min"], d["gap0"] - d["gap_ramp"] * score)

    def reset(self) -> None:
        self.pairs = []
        self.coins = []
        self.coins_spawned = 0
        self.powerups = []
        self.powerups_spawned = 0
        self._score = 0
        self._apply(0)

    def place_first(self) -> None:
        """Put a single stationary pipe pair on the Get-Ready screen."""
        self.pairs = [PipePair(C.FIRST_PIPE_X, self._random_gap_center(),
                               self.gap)]

    def _random_gap_center(self) -> float:
        lo = C.PIPE_GAP_MARGIN + C.PIPE_GAP / 2.0
        hi = C.GROUND_Y - C.PIPE_GAP_MARGIN - C.PIPE_GAP / 2.0
        return self.rng.uniform(lo, hi)

    def _spawn_x(self) -> float:
        return C.VIRT_W + int(C.PIPE_CAP_OVER) + 2.0

    def update(self, dt: float, score: int = 0) -> None:
        self._apply(score)
        for pair in self.pairs:
            pair.update(dt, self.speed)
        self.pairs = [p for p in self.pairs if not p.offscreen]
        for coin in self.coins:
            coin.x -= self.speed * dt
        self.coins = [c for c in self.coins
                      if not c.collected and c.x > -C.COIN_R]
        for pickup in self.powerups:
            pickup.x -= self.speed * dt
        self.powerups = [p for p in self.powerups
                         if not p.collected and p.x > -C.COIN_R]
        if not self.pairs or self.pairs[-1].x <= self._spawn_x() - C.PIPE_SPACING:
            oscillate = self._score >= C.OSCILLATE_SCORE
            phase = (self.rng.uniform(0.0, 2.0 * math.pi)
                     if oscillate else 0.0)
            pair = PipePair(self._spawn_x(), self._random_gap_center(),
                            self.gap, oscillate=oscillate, phase=phase)
            self.pairs.append(pair)
            # One roll decides the pickup: power-ups are rarer than coins
            # and a pair never carries both.  The coin band keeps its exact
            # COIN_CHANCE rate.
            roll = self.rng.random()
            if roll < C.POWERUP_CHANCE:
                kind = C.POWERUP_KINDS[
                    int(roll / C.POWERUP_CHANCE * len(C.POWERUP_KINDS))
                    % len(C.POWERUP_KINDS)]
                self.powerups.append(PowerUp(pair.x, pair.gap_center, kind))
                self.powerups_spawned += 1
            elif roll < C.POWERUP_CHANCE + C.COIN_CHANCE:
                self.coins.append(Coin(pair.x, pair.gap_center))
                self.coins_spawned += 1

    def check_scored(self, bird_x: float) -> int:
        """Award one point per pipe pair the bird has passed. Returns count."""
        gained = 0
        for pair in self.pairs:
            if not pair.scored and pair.x < bird_x:
                pair.scored = True
                gained += 1
        return gained

    def collides_with(self, cx: float, cy: float, r: float) -> bool:
        for pair in self.pairs:
            for rect in pair.body_rects():
                if circle_rect_collides(cx, cy, r, rect):
                    return True
        return False


# --------------------------------------------------------------------------
# Ground & parallax scenery
# --------------------------------------------------------------------------

class Ground:
    """Endlessly scrolling ground strip."""

    def __init__(self) -> None:
        self.offset = 0.0

    def update(self, dt: float, speed: float | None = None) -> None:
        sp = C.PIPE_SPEED if speed is None else speed
        self.offset = (self.offset + sp * dt) % C.GROUND_TILE_W

    def draw(self, surface: pygame.Surface, tile: pygame.Surface) -> None:
        w = tile.get_width()
        x = -int(self.offset)
        while x < C.VIRT_W:
            surface.blit(tile, (x, C.GROUND_Y))
            x += w


class Scenery:
    """Parallax clouds, distant skyline and foreground bushes."""

    def __init__(self) -> None:
        rng = random.Random(99)
        self.clouds: List[dict] = []
        for width in (26, 36, 48):
            self.clouds.append({
                "surf": art.make_cloud(width),
                "x": float(rng.uniform(0, C.VIRT_W)),
                "y": float(rng.uniform(8, 84)),
                "factor": rng.uniform(0.8, 1.3),
            })
        self.skyline_off = 0.0
        self.bush_off = 0.0

    def update(self, dt: float, speed: float | None = None) -> None:
        sp = C.PIPE_SPEED if speed is None else speed
        self.skyline_off = (self.skyline_off
                            + sp * C.SKYLINE_SPEED_FACTOR * dt) % C.VIRT_W
        self.bush_off = (self.bush_off
                          + sp * C.BUSH_SPEED_FACTOR * dt) % C.BUSH_TILE_W
        for cloud in self.clouds:
            cloud["x"] -= sp * C.CLOUD_SPEED_FACTOR * cloud["factor"] * dt
            if cloud["x"] < -cloud["surf"].get_width():
                cloud["x"] = float(C.VIRT_W + 4)
                cloud["y"] = float(random.uniform(8, 84))

    def draw(self, surface: pygame.Surface, skyline: pygame.Surface,
             bushes: pygame.Surface) -> None:
        # Distant skyline (tiled horizontally).
        sw = skyline.get_width()
        x = -int(self.skyline_off)
        y = C.GROUND_Y - C.SKYLINE_H
        while x < C.VIRT_W:
            surface.blit(skyline, (x, y))
            x += sw

        # Clouds drift in front of the skyline.
        for cloud in self.clouds:
            surface.blit(cloud["surf"],
                         (int(cloud["x"]), int(cloud["y"])))

        # Foreground bushes sit on the ground line.
        bw = bushes.get_width()
        x = -int(self.bush_off)
        by = C.GROUND_Y - C.BUSH_H
        while x < C.VIRT_W:
            surface.blit(bushes, (x, by))
            x += bw