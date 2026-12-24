"""Core game loop and state machine for the retro Flappy Bird clone.

The game renders to a small virtual-resolution canvas (pixel art) which is
upscaled with nearest-neighbour filtering and optionally overlaid with CRT
scanlines.  States follow the original game:

    MENU -> READY ("get ready") -> PLAYING -> DYING -> GAME_OVER -> READY...

All timing uses a fixed physics timestep so behaviour is identical regardless
of frame rate.
"""
from __future__ import annotations

import datetime
import enum
import json
import math
from typing import List, Optional, Tuple

import pygame

from . import art
from . import constants as C
from . import daily
from . import skins
from .audio import AudioEngine
from .daynight import SkyCycle, pick_start_phase
from .entities import Bird, Ground, PipeManager, Scenery
from .gamepad import GamepadInput
from .particles import ParticleSystem


class State(enum.Enum):
    MENU = "menu"
    READY = "ready"
    PLAYING = "playing"
    DYING = "dying"
    GAME_OVER = "game_over"
    STATS = "stats"


def _ease_out_cubic(t: float) -> float:
    t = min(max(t, 0.0), 1.0)
    return 1.0 - (1.0 - t) ** 3


class Game:
    """Owns the window, all entities and the state machine."""

    def __init__(self) -> None:
        # Initialise audio *before* pygame.init() so the pre_init() settings
        # (sample rate / channels) are honoured by the mixer.
        self.audio = AudioEngine()

        pygame.init()
        pygame.display.set_caption(C.WINDOW_CAPTION)

        # --- persistence ---------------------------------------------------
        self.best, self.mode, self.profile = self._load_profile()
        self.audio.set_volume(self.profile["volume"])

        # --- presentation assets (all procedural, generated once) ----------
        self.bird_frames = art.make_bird_frames(
            skins.resolve_palette(self.profile))
        self.stars = art.make_stars()
        self.moon = art.make_moon()
        self.coin_sprite = art.make_coin()
        self.powerup_sprites = {kind: art.make_powerup(kind)
                                for kind in C.POWERUP_KINDS}
        self._tint = pygame.Surface((C.VIRT_W, C.VIRT_H), pygame.SRCALPHA)
        self._bright = pygame.Surface((C.VIRT_W, C.VIRT_H), pygame.SRCALPHA)
        self.skyline = art.make_skyline()
        self.bushes = art.make_bushes()
        self.ground_tile = art.make_ground_tile()
        self.medals = {kind: art.make_medal(kind)
                       for _, kind in C.MEDAL_THRESHOLDS}
        self.scanlines = self._build_scanlines()

        try:  # window icon from the bird sprite
            pygame.display.set_icon(
                pygame.transform.scale(self.bird_frames[0], (32, 32))
            )
        except pygame.error:
            pass

        self.screen = pygame.display.set_mode((C.WINDOW_W, C.WINDOW_H))
        self.canvas = pygame.Surface((C.VIRT_W, C.VIRT_H))
        self.clock = pygame.time.Clock()

        # --- entities ------------------------------------------------------
        self.bird = Bird()
        self.pipes = PipeManager(self.mode)
        self.ground = Ground()
        self.scenery = Scenery()
        self.gamepad = GamepadInput()

        # --- game state ----------------------------------------------------
        self.state = State.MENU
        self.paused = False
        self.time = 0.0
        self.score = 0
        self.new_best = False
        self.last_rank: Optional[int] = None   # rank of the last run's entry
        self.death_timer = 0.0
        self.panel_t = 0.0          # game-over panel slide-in progress
        self.sky_cycle = SkyCycle()
        self.hit_stop = 0.0         # death freeze-frame remaining (s)
        self.shake = 0.0            # death screen-shake remaining (s)
        self.particles = ParticleSystem()
        self.skin_notice = ""       # transient "NEED n COINS" rejection
        self.skin_notice_t = 0.0    # when the notice expires
        self.first_flight_pending = False  # announce first flight on menu
        self.powerup: Optional[Tuple[str, float]] = None  # (kind, expiry)
        self.invuln_until = -1.0      # grace after a shielded hit
        self._acc = 0.0             # fixed-step accumulator

        self._enter_menu()

    # ------------------------------------------------------------------ save

    def _load_profile(self) -> Tuple[int, str, dict]:
        try:
            with open(C.BEST_SCORE_FILE, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError, json.JSONDecodeError):
            data = {}
        mode = data.get("mode", C.DEFAULT_DIFFICULTY)
        if mode not in C.DIFFICULTY_ORDER:
            mode = C.DEFAULT_DIFFICULTY
        profile = skins.validate_profile(data)
        scores = profile["scores"]
        best = scores[0]["score"] if scores else 0
        return best, mode, profile

    def _save_profile(self) -> None:
        try:
            with open(C.BEST_SCORE_FILE, "w", encoding="utf-8") as fh:
                json.dump({"best": self.best, "mode": self.mode,
                           "scores": self.profile["scores"],
                           "stats": self.profile["stats"],
                           "coins": self.profile["coins"],
                           "owned": self.profile["owned"],
                           "skin": self.profile["skin"],
                           "volume": self.profile["volume"],
                           "brightness": self.profile["brightness"],
                           "ghost": self.profile["ghost"]}, fh)
        except OSError:
            pass

    # ------------------------------------------------------------- state flow

    def _reset_world(self) -> None:
        self.bird = Bird()
        self.pipes.reset()
        if self.mode == C.DAILY_MODE:
            # Everyone who plays today faces the same run.
            self.pipes.rng = daily.seed_rng(daily.today())
        self.ground = Ground()
        self.sky_cycle = SkyCycle(pick_start_phase(self.pipes.rng))
        self.hit_stop = 0.0
        self.shake = 0.0
        self.particles.clear()
        self.score = 0
        self.new_best = False
        self.last_rank = None
        self.death_timer = 0.0
        self.panel_t = 0.0
        self.powerup = None
        self.invuln_until = -1.0
        self.audio.set_intensity(False)
        # Ghost-replay recording for this run (promoted to the profile
        # only when the run beats the best score).
        self.ghost_frames: List[float] = []
        self.ghost_flaps: List[int] = []
        self.ghost_frame = 0        # physics frames completed this run
        self.ghost_anim_t = 0.0     # wing-animation clock for replay

    def _enter_menu(self) -> None:
        self._reset_world()
        self.paused = False
        if self.first_flight_pending:
            self.first_flight_pending = False
            self.skin_notice = "FIRST FLIGHT LOGGED"
            self.skin_notice_t = self.time + 2.5
        self.state = State.MENU
        self.audio.play_menu_music()

    def _enter_ready(self) -> None:
        self._reset_world()
        self.paused = False
        self.pipes.place_first()
        self.state = State.READY
        self.audio.play_menu_music()

    def _start_playing(self) -> None:
        self.state = State.PLAYING
        self.audio.start_music()
        self._flap()

    def _flap(self) -> None:
        self.bird.flap()
        self.ghost_flaps.append(self.ghost_frame)
        self.audio.play_flap()
        self.particles.burst_puff(self.bird.x - 5.0, self.bird.y + 5.0)

    def _record_run(self) -> None:
        """Insert the finished run into the top-10 table and persist it.

        ``last_rank`` becomes the 1-based position of the new entry, or
        ``None`` when the run does not reach the table.  Ties keep the
        older entry ahead (stable sort); ``new_best`` stays "strictly beat
        the previous top score".
        """
        scores = self.profile["scores"]
        prev_best = scores[0]["score"] if scores else 0
        entry = {"score": self.score,
                 "date": datetime.date.today().strftime(skins.DATE_FORMAT),
                 "mode": self.mode}
        stats = self.profile["stats"]
        if not stats["first_flight"]:
            stats["first_flight"] = entry["date"]
            self.first_flight_pending = True
        table = sorted(scores + [entry], key=lambda e: e["score"], reverse=True)
        rank = next(i for i, e in enumerate(table) if e is entry)
        self.profile["scores"] = table[:skins.MAX_SCORES]
        self.best = self.profile["scores"][0]["score"]
        self.new_best = self.score > prev_best
        self.last_rank = rank + 1 if rank < skins.MAX_SCORES else None
        if self.new_best and self.ghost_frames:
            # This run is the new benchmark: its replay becomes the ghost.
            self.profile["ghost"] = {
                "frames": list(self.ghost_frames),
                "flaps": list(self.ghost_flaps),
                "score": self.score,
                "date": entry["date"],
            }
        self._save_profile()

    def _die(self) -> None:
        self.state = State.DYING
        self.death_timer = 0.5
        self.hit_stop = C.HIT_STOP_TIME
        self.shake = C.SHAKE_TIME
        self.particles.burst_feathers(self.bird.x, self.bird.y)
        self.audio.play_hit()
        self._record_run()

    def _enter_game_over(self) -> None:
        self.state = State.GAME_OVER
        self.panel_t = 0.0
        self.audio.play_gameover()
        self.audio.play_menu_music()
        self.audio.set_intensity(False)

    def _cycle_mode(self, direction: int) -> None:
        """Switch the difficulty preset from the menu (wraps both ways)."""
        order = C.DIFFICULTY_ORDER
        idx = order.index(self.mode)
        self.mode = order[(idx + direction) % len(order)]
        self.pipes.set_difficulty(self.mode)
        self._save_profile()
        self.audio.play_blip()

    def _apply_skin(self) -> None:
        """Rebuild the bird frames with the selected skin's palette."""
        self.bird_frames = art.make_bird_frames(
            skins.resolve_palette(self.profile))

    def _cycle_skin(self, direction: int) -> None:
        """Preview the next skin; unowned ones auto-buy when affordable.

        An unaffordable skin stays selected as a cosmetic preview with a
        NEED notice; validate_profile drops unowned selections on reload.
        """
        new_id = skins.cycle_skin(self.profile, direction)
        if new_id not in self.profile["owned"]:
            if skins.can_afford(self.profile, new_id):
                skins.buy(self.profile, new_id)
            else:
                cost = skins.get_skin(new_id)["cost"]
                self.skin_notice = f"NEED {cost} COINS"
                self.skin_notice_t = self.time + 1.2
        self._apply_skin()
        self._save_profile()
        self.audio.play_blip()

    def _adjust_volume(self, delta: float) -> None:
        """Nudge the master volume by ``delta`` (0.0-1.0) and persist it."""
        self.profile["volume"] = round(
            min(1.0, max(0.0, self.profile["volume"] + delta)), 2)
        self.audio.set_volume(self.profile["volume"])
        self._save_profile()

    def _adjust_brightness(self, delta: float) -> None:
        """Nudge the screen brightness by ``delta`` (0.5-1.5) and persist."""
        self.profile["brightness"] = round(
            min(1.5, max(0.5, self.profile["brightness"] + delta)), 2)
        self._save_profile()

    # ----------------------------------------------------------------- input

    def action(self) -> None:
        """Primary input (space / click / up): flap or advance the UI."""
        if self.paused:
            return
        if self.state is State.MENU:
            self._enter_ready()
        elif self.state is State.READY:
            self._start_playing()
        elif self.state is State.PLAYING:
            self._flap()
        elif self.state is State.GAME_OVER:
            self._enter_ready()
        # DYING ignores input, like the original.

    def _handle_key(self, key: int) -> None:
        if self.paused:
            # Settings overlay owns the arrows; P / ESC close it.
            if key in (pygame.K_LEFT, pygame.K_RIGHT):
                self._adjust_volume(-0.1 if key == pygame.K_LEFT else 0.1)
                return
            if key in (pygame.K_UP, pygame.K_DOWN):
                self._adjust_brightness(0.1 if key == pygame.K_UP else -0.1)
                return
            if key in (pygame.K_p, pygame.K_ESCAPE):
                self.paused = False
                return
        if key == pygame.K_s and self.state is State.MENU \
                and not self.paused:
            self._save_profile()
            self.state = State.STATS
            self.audio.play_blip()
        elif key == pygame.K_s and self.state is State.STATS:
            self._enter_menu()
        elif key in (pygame.K_UP, pygame.K_DOWN) \
                and self.state is State.MENU:
            self._cycle_skin(-1 if key == pygame.K_UP else 1)
        elif key in (pygame.K_SPACE, pygame.K_UP, pygame.K_w):
            self.action()
        elif key == pygame.K_ESCAPE:
            if self.state is State.STATS:
                self._enter_menu()
            elif self.state is State.MENU:
                raise SystemExit
            elif self.state is not State.DYING:
                self._enter_menu()
        elif key == pygame.K_p:
            if self.state in (State.MENU, State.PLAYING):
                self.paused = True
        elif key == pygame.K_m:
            self.audio.toggle_mute()
        elif key in (pygame.K_LEFT, pygame.K_RIGHT) \
                and self.state is State.MENU:
            self._cycle_mode(-1 if key == pygame.K_LEFT else 1)
        elif key == pygame.K_r and self.state is State.GAME_OVER:
            self._enter_ready()

    def _handle_events(self) -> None:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                raise SystemExit
            elif event.type == pygame.KEYDOWN:
                self._handle_key(event.key)
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                self.action()

    def _poll_gamepad(self, dt: float) -> None:
        """Feed newly pressed gamepad actions through the same paths as keys.

        Runs before the paused early-return in :meth:`update` so the start
        button can unpause; ``action()`` ignores input while paused, exactly
        like the space key.
        """
        for action in self.gamepad.poll(dt):
            if action == "flap":
                self.action()
            elif self.paused:
                self.paused = False          # start unpauses, like P
            elif self.state in (State.MENU, State.PLAYING):
                self.paused = True           # start pauses, like P

    # --------------------------------------------------------------- updating

    def update(self, dt: float) -> None:
        """Advance the simulation by ``dt`` seconds (fixed step)."""
        self._poll_gamepad(dt)
        if self.paused:
            return
        if self.shake > 0.0:
            self.shake = max(0.0, self.shake - dt)
        if self.hit_stop > 0.0:
            self.hit_stop = max(0.0, self.hit_stop - dt)
            return
        self.time += dt
        self.sky_cycle.update(dt, self.score)
        self.particles.update(dt)
        if self.skin_notice and self.time >= self.skin_notice_t:
            self.skin_notice = ""

        if self.state in (State.MENU, State.READY):
            # Bird hovers in place; nothing else moves.
            self.bird.anim_t += dt
        elif self.state is State.PLAYING:
            self._update_playing(dt)
        elif self.state is State.DYING:
            self._update_dying(dt)
        elif self.state is State.GAME_OVER:
            self.panel_t = min(1.0, self.panel_t + dt * 3.0)

    def _update_playing(self, dt: float) -> None:
        self.audio.set_intensity(self.score >= C.INTENSITY_SCORE)
        self.profile["stats"]["playtime"] += dt
        kind = self._active_powerup()
        if kind == "slowmo":
            dt *= C.SLOWMO_SCALE
        self.bird.update(dt)
        self.ghost_frame += 1
        self.ghost_anim_t += dt
        if len(self.ghost_frames) < C.GHOST_MAX_FRAMES:
            self.ghost_frames.append(self.bird.y)
        self.pipes.update(dt, self.score)
        self.ground.update(dt, self.pipes.speed)
        self.scenery.update(dt, self.pipes.speed)

        # Pairs about to be scored, captured before check_scored marks them.
        scoring = [p for p in self.pipes.pairs
                   if not p.scored and p.x < self.bird.x]
        gained = self.pipes.check_scored(self.bird.x)
        if gained:
            self.audio.play_score()
            stats = self.profile["stats"]
            stats["pipes"] += gained
            if kind == "double":
                gained *= 2
            self.score += gained
            for pair in scoring:
                gap_top = pair.gap_center - pair.gap / 2.0
                gap_bottom = pair.gap_center + pair.gap / 2.0
                clearance = min(
                    (self.bird.y - C.BIRD_HITBOX_R) - gap_top,
                    gap_bottom - (self.bird.y + C.BIRD_HITBOX_R))
                if clearance < C.NEAR_MISS_PX:
                    stats["near_misses"] += 1
            self._save_profile()

        for coin in self.pipes.coins:
            if not coin.collected and coin.collides_with(*self.bird.hitbox):
                coin.collected = True
                self.profile["coins"] += 1
                self.particles.burst_sparkle(coin.x, coin.y)
                self._save_profile()
                self.audio.play_coin()

        for pickup in self.pipes.powerups:
            if not pickup.collected \
                    and pickup.collides_with(*self.bird.hitbox):
                pickup.collected = True
                self.powerup = (pickup.kind,
                                self.time + C.POWERUP_TIMES[pickup.kind])
                self.particles.burst_sparkle(pickup.x, pickup.y)
                self.audio.play_powerup()

        # Ground collision.
        if self.bird.y + C.BIRD_HITBOX_R >= C.GROUND_Y:
            self.bird.y = C.GROUND_Y - C.BIRD_HITBOX_R
            if self._hit_shield() or self.time < self.invuln_until:
                self.bird.vy = C.FLAP_VELOCITY * 0.6   # bounce, stay alive
            else:
                self._die()
                return

        # Pipe collision.
        if self.time >= self.invuln_until \
                and self.pipes.collides_with(*self.bird.hitbox):
            if not self._hit_shield():
                self._die()

    def _active_powerup(self) -> Optional[str]:
        """Kind of the active power-up, or None; clears an expired slot."""
        if self.powerup is not None and self.time >= self.powerup[1]:
            self.powerup = None
        return self.powerup[0] if self.powerup is not None else None

    def _hit_shield(self) -> bool:
        """Consume an active shield; True when the hit was absorbed."""
        if self._active_powerup() != "shield":
            return False
        self.powerup = None
        self.invuln_until = self.time + C.SHIELD_INVULN_TIME
        self.particles.burst_sparkle(self.bird.x, self.bird.y)
        self.audio.play_blip()
        return True

    def _update_dying(self, dt: float) -> None:
        self.bird.update_dying(dt)
        self.death_timer -= dt
        if self.death_timer <= 0.0:
            self._enter_game_over()

    # --------------------------------------------------------------- drawing

    def _build_scanlines(self) -> pygame.Surface:
        surf = pygame.Surface((C.WINDOW_W, C.WINDOW_H), pygame.SRCALPHA)
        for y in range(0, C.WINDOW_H, C.SCALE):
            pygame.draw.line(surf, (0, 0, 0, C.SCANLINE_ALPHA), (0, y),
                             (C.WINDOW_W, y), 1)
        return surf

    def _draw_panel(self, rect: pygame.Rect) -> None:
        """Classic retro dialog box: white fill, black border, shading."""
        pygame.draw.rect(self.canvas, art.PANEL_BORDER, rect.inflate(2, 2))
        pygame.draw.rect(self.canvas, art.PANEL, rect)
        pygame.draw.line(self.canvas, art.PANEL_SHADE,
                         (rect.left + 1, rect.bottom - 1),
                         (rect.right - 2, rect.bottom - 1), 1)
        pygame.draw.line(self.canvas, art.PANEL_SHADE,
                         (rect.right - 1, rect.top + 1),
                         (rect.right - 1, rect.bottom - 2), 1)

    def _medal_for(self, score: int) -> Optional[str]:
        for threshold, kind in C.MEDAL_THRESHOLDS:
            if score >= threshold:
                return kind
        return None

    def _draw_ghost(self) -> None:
        """Translucent replay of the best run, aligned by frame number.

        The ghost is not simulated and does not collide: it simply shows
        where the bird was at this point of the benchmark run.  On frames
        where the best run flapped, its wings snap up as an input echo.
        """
        if self.state is not State.PLAYING:
            return
        ghost = self.profile["ghost"]
        if not ghost:
            return
        frames = ghost["frames"]
        idx = self.ghost_frame
        if idx >= len(frames):
            return                       # the benchmark run is over
        seq = (1, 0, 2, 1)               # same wing cycle as the live bird
        frame = 1 if idx in ghost["flaps"] else \
            seq[int(self.ghost_anim_t * 10.0) % 4]
        img = self.bird_frames[frame].copy()
        img.set_alpha(C.GHOST_ALPHA)
        self.canvas.blit(img,
                         img.get_rect(center=(int(C.BIRD_X),
                                              int(frames[idx]))))

    def _draw_bird(self) -> None:
        if self.state is State.MENU:
            # Left of the leaderboard table so the two never collide.
            self.bird.x = 24.0
            self.bird.y = 120 + C.MENU_BOB_AMPLITUDE * \
                math.sin(self.time * C.MENU_BOB_SPEED)
            self.bird.draw(self.canvas, self.bird_frames, angle=0.0)
        elif self.state is State.READY:
            self.bird.y = C.START_Y + C.MENU_BOB_AMPLITUDE * \
                math.sin(self.time * C.MENU_BOB_SPEED)
            self.bird.draw(self.canvas, self.bird_frames, angle=0.0)
        elif self.state is State.STATS:
            return  # the career-stats screen is text only
        elif self.state is State.PLAYING and self.time < self.invuln_until \
                and int(self.time * 12) % 2 == 0:
            return  # blink while invulnerable after a shield save
        else:
            self.bird.draw(self.canvas, self.bird_frames)

    def _draw_left(self, text: str, x: int, y: int,
                   colour: Tuple[int, int, int]) -> None:
        """draw_text with the glyph column starting at ``x`` (6 px / char)."""
        art.draw_text(self.canvas, text, 1,
                      (x + (len(text) * 6 - 1) / 2, y),
                      colour, art.TEXT_BLACK, 1)

    def _draw_leaderboard(self) -> None:
        """Top-10 table: rank, score and date of every saved run."""
        self._draw_left("TOP 10", 40, 74, art.TEXT_GRAY)
        scores = self.profile["scores"]
        if not scores:
            self._draw_left("NO SCORES YET", 40, 86, art.TEXT_GRAY)
            return
        for i, entry in enumerate(scores):
            row = f"{i + 1:>2} {entry['score']:>3} {entry['date']}"
            self._draw_left(row, 40, 82 + 8 * i, art.TEXT_WHITE)

    def _draw_menu(self) -> None:
        art.draw_text(self.canvas, "FLAPPY", 2, (C.VIRT_W / 2, 40),
                      art.TEXT_WHITE, art.TEXT_BLACK, 1)
        art.draw_text(self.canvas, "BIRD", 2, (C.VIRT_W / 2, 62),
                      art.TEXT_WHITE, art.TEXT_BLACK, 1)
        self._draw_leaderboard()
        skin = skins.get_skin(self.profile["skin"])
        skin_label = f"SKIN: {skin['name']}"
        if self.profile["skin"] not in self.profile["owned"]:
            skin_label += f" ({skin['cost']})"
        art.draw_text(self.canvas, skin_label, 1,
                      (C.VIRT_W / 2, 164), art.TEXT_WHITE, art.TEXT_BLACK, 1)
        if self.skin_notice:
            art.draw_text(self.canvas, self.skin_notice, 1,
                          (C.VIRT_W / 2, 174), art.TEXT_RED,
                          art.TEXT_BLACK, 1)
        else:
            art.draw_text(self.canvas, "S-STATS LR-MODE UD-SKIN", 1,
                          (C.VIRT_W / 2, 174), art.TEXT_GRAY,
                          art.TEXT_BLACK, 1)
        art.draw_text(self.canvas,
                      f"MODE: {C.MODE_LABELS[self.mode]}   "
                      f"COINS {self.profile['coins']}", 1,
                      (C.VIRT_W / 2, 184), art.TEXT_WHITE, art.TEXT_BLACK, 1)
        if int(self.time * 2) % 2 == 0:  # blink
            art.draw_text(self.canvas, "PRESS SPACE OR CLICK", 1,
                          (C.VIRT_W / 2, 194), art.TEXT_WHITE, art.TEXT_BLACK, 1)

    def _draw_ready(self) -> None:
        art.draw_text(self.canvas, "GET READY", 1, (C.VIRT_W / 2, 56),
                      art.TEXT_WHITE, art.TEXT_BLACK, 1)
        if self.mode == C.DAILY_MODE:
            art.draw_text(self.canvas,
                          f"TODAY {daily.today():%Y-%m-%d}", 1,
                          (C.VIRT_W / 2, 70), art.TEXT_GRAY,
                          art.TEXT_BLACK, 1)
        art.draw_text(self.canvas, "SPACE / CLICK TO FLAP!", 1,
                      (C.VIRT_W / 2, 160), art.TEXT_WHITE, art.TEXT_BLACK, 1)

    def _draw_score_hud(self) -> None:
        art.draw_text(self.canvas, str(self.score), 2, (C.VIRT_W / 2, 22),
                      art.TEXT_WHITE, art.TEXT_BLACK, 1)
        self.canvas.blit(self.coin_sprite, (C.VIRT_W - 30, 6))
        art.draw_text(self.canvas, str(self.profile["coins"]), 1,
                      (C.VIRT_W - 12, 10), art.TEXT_WHITE, art.TEXT_BLACK, 1)
        if self.state is State.PLAYING and self.powerup is not None:
            kind, expiry = self.powerup
            remaining = max(0.0, expiry - self.time)
            art.draw_text(self.canvas, f"{kind.upper()} {remaining:.0f}S", 1,
                          (C.VIRT_W / 2, 38), art.TEXT_WHITE, art.TEXT_BLACK, 1)

    def _draw_game_over(self) -> None:
        offset = int((1.0 - _ease_out_cubic(self.panel_t)) * -160)

        art.draw_text(self.canvas, "GAME OVER", 1,
                      (C.VIRT_W / 2, 52 + offset),
                      art.TEXT_RED, art.TEXT_WHITE, 1)

        panel = pygame.Rect(0, 0, 116, 86)
        panel.center = (C.VIRT_W // 2, 120 + offset)
        self._draw_panel(panel)

        art.draw_text(self.canvas, "SCORE", 1,
                      (panel.centerx - 26, panel.top + 16),
                      art.TEXT_GRAY, None)
        art.draw_text(self.canvas, str(self.score), 1,
                      (panel.centerx - 26, panel.top + 34),
                      art.TEXT_WHITE, art.TEXT_BLACK, 1)

        medal = self._medal_for(self.score)
        medal_pos = (panel.right - 26, panel.top + 30)
        if medal:
            self.canvas.blit(self.medals[medal],
                             (medal_pos[0] - 11, medal_pos[1] - 11))
        else:
            pygame.draw.circle(self.canvas, art.PANEL_SHADE, medal_pos, 10, 1)
            art.draw_text(self.canvas, "?", 1, medal_pos, art.TEXT_GRAY, None)

        if self.last_rank is None:
            # The run did not reach the top-10 table.
            art.draw_text(self.canvas, f"BEST {self.best}", 1,
                          (panel.centerx, panel.bottom - 14),
                          art.TEXT_WHITE, art.TEXT_BLACK, 1)
        else:
            rank_line = f"RANK #{self.last_rank}"
            self._draw_left(rank_line, panel.left + 8, panel.bottom - 14,
                            art.TEXT_WHITE)
            if self.new_best:
                art.draw_text(self.canvas, "NEW", 1,
                              (panel.right - 20, panel.bottom - 14),
                              art.TEXT_RED, art.TEXT_WHITE, 1)

        if self.mode == C.DAILY_MODE:
            # The shareable result code lives inside the scorecard.
            art.draw_text(self.canvas,
                          daily.result_code(self.score, daily.today()), 1,
                          (panel.centerx, panel.top + 54),
                          art.TEXT_WHITE, art.TEXT_BLACK, 1)

        if self.panel_t >= 1.0:
            art.draw_text(self.canvas, "SPACE - PLAY AGAIN", 1,
                          (C.VIRT_W / 2, 176), art.TEXT_WHITE, art.TEXT_BLACK, 1)
            art.draw_text(self.canvas, "ESC - MENU", 1,
                          (C.VIRT_W / 2, 188), art.TEXT_GRAY, art.TEXT_BLACK, 1)

    def _draw_stats(self) -> None:
        stats = self.profile["stats"]
        art.draw_text(self.canvas, "CAREER STATS", 2, (C.VIRT_W / 2, 62),
                      art.TEXT_WHITE, art.TEXT_BLACK, 1)
        rows = [
            f"PIPES PASSED {stats['pipes']}",
            f"PLAYTIME {int(stats['playtime'])}S",
            f"NEAR MISSES {stats['near_misses']}",
            f"FIRST FLIGHT {stats['first_flight'] or '-' * 10}",
        ]
        for i, row in enumerate(rows):
            art.draw_text(self.canvas, row, 1, (C.VIRT_W / 2, 100 + 16 * i),
                          art.TEXT_WHITE, art.TEXT_BLACK, 1)
        art.draw_text(self.canvas, "ESC - BACK", 1, (C.VIRT_W / 2, 170),
                      art.TEXT_GRAY, art.TEXT_BLACK, 1)

    def _draw_pause_overlay(self) -> None:
        overlay = pygame.Surface((C.VIRT_W, C.VIRT_H), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 140))
        self.canvas.blit(overlay, (0, 0))
        cx = C.VIRT_W / 2
        art.draw_text(self.canvas, "PAUSED", 1, (cx, 100),
                      art.TEXT_WHITE, art.TEXT_BLACK, 1)
        art.draw_text(self.canvas,
                      f"VOLUME {round(self.profile['volume'] * 100)}%", 1,
                      (cx, 116), art.TEXT_WHITE, art.TEXT_BLACK, 1)
        art.draw_text(self.canvas,
                      f"BRIGHTNESS {round(self.profile['brightness'] * 100)}%",
                      1, (cx, 128), art.TEXT_WHITE, art.TEXT_BLACK, 1)
        art.draw_text(self.canvas, "LEFT/RIGHT-VOL", 1, (cx, 146),
                      art.TEXT_GRAY, art.TEXT_BLACK, 1)
        art.draw_text(self.canvas, "UP/DN-BRIGHT", 1, (cx, 158),
                      art.TEXT_GRAY, art.TEXT_BLACK, 1)
        art.draw_text(self.canvas, "P-RESUME", 1, (cx, 170),
                      art.TEXT_WHITE, art.TEXT_BLACK, 1)

    def draw(self) -> None:
        c = self.canvas
        c.fill(self.sky_cycle.sky)
        if self.sky_cycle.night > 0.01:
            self.stars.set_alpha(int(255 * self.sky_cycle.night))
            c.blit(self.stars, (0, 0))
            self.moon.set_alpha(int(255 * self.sky_cycle.night))
            c.blit(self.moon, C.MOON_POS)
        self.scenery.draw(c, self.skyline, self.bushes)

        if self.state in (State.READY, State.PLAYING, State.DYING,
                          State.GAME_OVER):
            for pair in self.pipes.pairs:
                pair.draw(c)
            for coin in self.pipes.coins:
                if not coin.collected:
                    coin.draw(c, self.coin_sprite)
            for pickup in self.pipes.powerups:
                if not pickup.collected:
                    pickup.draw(c, self.powerup_sprites[pickup.kind])

        self.ground.draw(c, self.ground_tile)
        self._draw_ghost()
        self._draw_bird()
        self.particles.draw(c)

        if self.sky_cycle.tint_alpha > 0:
            self._tint.fill((*self.sky_cycle.tint, self.sky_cycle.tint_alpha))
            c.blit(self._tint, (0, 0))

        if self.state is State.MENU:
            self._draw_menu()
        elif self.state is State.READY:
            self._draw_ready()
        elif self.state in (State.PLAYING, State.DYING):
            self._draw_score_hud()
        elif self.state is State.GAME_OVER:
            self._draw_score_hud()
            self._draw_game_over()
        elif self.state is State.STATS:
            self._draw_stats()

        if self.paused:
            self._draw_pause_overlay()

        if self.audio.muted:
            art.draw_text(c, "MUTED", 1, (16, 8), art.TEXT_GRAY,
                          art.TEXT_BLACK, 1)

        b = self.profile["brightness"]
        if b != 1.0:
            if b < 1.0:
                self._bright.fill((0, 0, 0, int((1.0 - b) * 255)))
            else:
                self._bright.fill((255, 255, 255, int((b - 1.0) * 170)))
            c.blit(self._bright, (0, 0))

        # Present: nearest-neighbour upscale + optional CRT scanlines.
        # Death shake offsets the whole presented frame.
        ox = oy = 0
        if self.shake > 0.0:
            amp = 5.0 * self.shake / C.SHAKE_TIME
            ox = int(round(math.sin(self.time * 91.0) * amp))
            oy = int(round(math.cos(self.time * 77.0) * amp * 0.6))
        self.screen.fill(art.PANEL_BORDER)
        self.screen.blit(
            pygame.transform.scale(c, (C.WINDOW_W, C.WINDOW_H)), (ox, oy)
        )
        if C.CRT_SCANLINES:
            self.screen.blit(self.scanlines, (0, 0))
        pygame.display.flip()

    # ----------------------------------------------------------- main loop

    def run(self) -> None:
        try:
            while True:
                dt = min(self.clock.tick(C.FPS) / 1000.0, C.MAX_FRAME_TIME)
                self._handle_events()

                # Fixed-timestep simulation for deterministic physics.
                self._acc += dt
                while self._acc >= C.PHYSICS_STEP:
                    self.update(C.PHYSICS_STEP)
                    self._acc -= C.PHYSICS_STEP

                self.draw()
        except SystemExit:
            pass
        finally:
            self.audio.stop_music()
            pygame.quit()


def main() -> None:
    """Application entry point."""
    Game().run()


if __name__ == "__main__":
    main()