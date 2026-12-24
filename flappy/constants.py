"""Central configuration for the retro Flappy Bird clone.

Every tunable gameplay / presentation value lives here so that balance and
style changes can be made in one place without touching game logic.

The game is rendered on a small "virtual" retro resolution (144x256) which
is upscaled with nearest-neighbour filtering to the window size, producing
crunchy pixel graphics.  All gameplay values below are expressed in
*virtual* pixels and seconds.
"""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

#: File used to persist the player's best score between sessions.
BEST_SCORE_FILE = PROJECT_ROOT / "best_score.json"

# ----------------------------------------------------------------- window --
VIRT_W = 144                  # virtual (pixel-art) resolution
VIRT_H = 256
SCALE = 3                     # nearest-neighbour upscale factor
WINDOW_W = VIRT_W * SCALE     # 432
WINDOW_H = VIRT_H * SCALE     # 768
WINDOW_CAPTION = "FLAPPY BIRD - retro edition"
FPS = 120
PHYSICS_STEP = 1.0 / 120.0    # fixed simulation step (seconds)
MAX_FRAME_TIME = 0.25         # clamp for lag spikes / alt-tab returns

# CRT-style presentation -----------------------------------------------
CRT_SCANLINES = True          # draw subtle scanlines over the window
SCANLINE_ALPHA = 20

# ------------------------------------------------------------ world layout --
GROUND_H = 56
GROUND_Y = VIRT_H - GROUND_H          # y coordinate of the ground surface
GROUND_TILE_W = 72                    # width of the repeating ground tile
BUSH_TILE_W = 72                      # width of the repeating bush tile
BUSH_H = 14
SKYLINE_H = 56

# -------------------------------------------------------------------- bird --
BIRD_X = 44                 # fixed horizontal position of the bird
BIRD_W = 16                 # sprite size (virtual px)
BIRD_H = 12
BIRD_HITBOX_R = 5           # collision circle radius
NEAR_MISS_PX = 15           # edge clearance below this counts as a near miss
START_Y = 108               # bird altitude on the "Get Ready" screen
GRAVITY = 830.0             # px / s^2
FLAP_VELOCITY = -215.0      # px / s upward impulse applied by a flap
GHOST_ALPHA = 110           # translucency of the best-run ghost bird
GHOST_MAX_FRAMES = 120 * 180  # replay data cap: 3 minutes of physics frames
MAX_FALL_SPEED = 330.0      # terminal velocity, px / s
MENU_BOB_AMPLITUDE = 4.0    # idle hover animation (px)
MENU_BOB_SPEED = 5.0        # idle hover animation (rad / s)

# ------------------------------------------------------------------- pipes --
PIPE_SPEED = 78.0           # horizontal scroll speed, px / s
PIPE_SPACING = 118.0        # horizontal distance between pipe pairs
PIPE_W = 40.0               # body width
PIPE_CAP_H = 13.0           # pipe cap height
PIPE_CAP_OVER = 3.0         # cap overhang per side (cap is wider than body)
PIPE_GAP = 52.0             # vertical opening between the pipe caps
PIPE_GAP_MARGIN = 24.0      # keep the gap away from the sky / ground edges
COIN_R = 4.0                # collectible coin radius (pickup hitbox)
COIN_CHANCE = 0.35          # probability a spawned pipe pair carries a coin
HIT_STOP_TIME = 0.09        # freeze-frame on death (impact feel)
SHAKE_TIME = 0.3            # screen-shake duration after death
FIRST_PIPE_X = 136.0        # pipe position on the "Get Ready" screen; placed
                            # far enough right to give ~0.8 s of reaction time
                            # -------------------------------------------------------------- difficulty --
# Presets scale pipe speed and gap size with the run's score.  ``speed0`` /
# ``gap0`` are the values at score 0; ``speed_ramp`` / ``gap_ramp`` are the
# per-point changes, clamped by the ``*_max`` / ``*_min`` bounds.
DIFFICULTIES = {
    "chill":  {"speed0": 66.0, "speed_max": 100.0, "gap0": 58.0,
               "gap_min": 46.0, "speed_ramp": 0.8, "gap_ramp": 0.35},
    "normal": {"speed0": PIPE_SPEED, "speed_max": 118.0, "gap0": PIPE_GAP,
               "gap_min": 40.0, "speed_ramp": 1.2, "gap_ramp": 0.5},
    "insane": {"speed0": 92.0, "speed_max": 150.0, "gap0": 46.0,
               "gap_min": 34.0, "speed_ramp": 1.8, "gap_ramp": 0.7},
}
DAILY_MODE = "daily"         # fourth mode: date-seeded run on the normal preset
DIFFICULTY_ORDER = ("chill", "normal", "insane", DAILY_MODE)
DEFAULT_DIFFICULTY = "normal"
MODE_LABELS = {"chill": "CHILL", "normal": "NORMAL", "insane": "INSANE",
               "daily": "DAILY"}

# --------------------------------------------------------------- day/night --
# The sky advances through DAY_NIGHT_PHASES every DAY_NIGHT_PERIOD points.
DAY_NIGHT_PERIOD = 10         # score points per phase
DAY_NIGHT_BLEND = 1.6         # seconds to ease into a new phase
DAY_NIGHT_PHASES = ("day", "dusk", "night", "dawn")
# A run starts on a weighted-random phase; day is the most common start.
START_PHASE_WEIGHTS = (0.50, 1 / 6, 1 / 6, 1 / 6)
PHASE_SKY = {                 # PICO-8 palette
    "day":   (41, 173, 255),   # = SKY_COLOR
    "dusk":  (131, 118, 156),
    "night": (29, 43, 83),
    "dawn":  (255, 204, 170),
}
PHASE_TINT = {                # (rgb, alpha) wash over the whole world
    "day":   ((0, 0, 0), 0),
    "dusk":  ((131, 118, 156), 45),
    "night": ((29, 43, 83), 95),
    "dawn":  ((255, 204, 170), 30),
}
MOON_POS = (118, 18)          # top-right anchor for the night moon sprite

# --------------------------------------------------------------- parallax --
SKYLINE_SPEED_FACTOR = 0.30   # distant city scroll factor
BUSH_SPEED_FACTOR = 0.60      # foreground bushes scroll factor
CLOUD_SPEED_FACTOR = 0.15     # cloud drift factor

# ----------------------------------------------------------------- gamepad --
AXIS_DEADZONE = 0.3          # stick travel ignored near centre (-1.0..1.0)

# ---------------------------------------------------------------- motion --
OSCILLATE_SCORE = 20           # score at which new pipe pairs start drifting
OSC_AMPLITUDE = 12.0           # vertical drift of the gap centre, px
OSC_OMEGA = 1.5                # drift angular frequency, rad/s

# -------------------------------------------------------------- power-ups --
# A rare pickup can spawn in a pipe gap instead of a coin (one rng roll per
# spawn decides both).  One power-up is active at a time; picking up another
# replaces the current one.
POWERUP_CHANCE = 0.06          # probability a spawned pipe pair carries one
POWERUP_KINDS = ("shield", "slowmo", "double")
POWERUP_TIMES = {"shield": 10.0, "slowmo": 5.0, "double": 5.0}
SLOWMO_SCALE = 0.5             # world time scale while slow-mo is active
SHIELD_INVULN_TIME = 1.0       # grace period after a shielded hit

# ------------------------------------------------------------------- audio --
SAMPLE_RATE = 22050
MASTER_VOLUME = 0.7
MUSIC_VOLUME = 0.22         # deliberately quiet - it plays under the SFX
SFX_VOLUME = 0.75
BPM = 118                   # chiptune loop tempo (calmer = less fatigue)
BPM_MENU = 92               # slower tempo for the calm menu theme
INTENSITY_SCORE = 30        # score at which the intense music layer engages

# ------------------------------------------------------------------ medals --
# (threshold, kind) ordered from best to worst.
MEDAL_THRESHOLDS = [
    (40, "platinum"),
    (30, "gold"),
    (20, "silver"),
    (10, "bronze"),
]

# ------------------------------------------------------------------ colours --
SKY_COLOR = (41, 173, 255)   # retro sky blue (PICO-8 palette)