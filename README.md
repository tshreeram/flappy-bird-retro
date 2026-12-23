# FLAPPY BIRD — Retro Edition

A 1:1-style clone of the classic *Flappy Bird*, rebuilt with a chunky
**retro / 8-bit aesthetic**: pixel-art sprites, a PICO-8/NES-style palette,
pixel text, an original chiptune soundtrack and CRT scanlines.

Everything — graphics **and** audio — is generated procedurally at runtime,
so the repository ships with zero binary assets.

## Features

| Feature | Details |
|---|---|
| Classic gameplay | Gravity, flap impulse, pipe gaps, one-touch controls |
| Retro rendering | 144×256 virtual pixel-art resolution upscaled ×3 (nearest-neighbour), optional CRT scanlines |
| Retro audio | Original chiptune loop (square lead / triangle bass / noise hats) + 8-bit style SFX, all synthesised with NumPy |
| Full game flow | Menu → Get Ready → Playing → Death → Game Over → restart |
| Scoring & medals | Score per pipe passed; bronze / silver / gold / platinum medals (10 / 20 / 30 / 40) |
| Best score | Persisted to `best_score.json` between sessions |
| Death sequence | White flash, nose-dive fall, ground bounce, sliding score panel |
| Quality of life | Pause, mute, best-score tracking, fixed-timestep physics (frame-rate independent) |

## Controls

| Input | Action |
|---|---|
| `SPACE` / `↑` / `W` / Left click | Flap (also start / restart) |
| `P` | Pause / resume |
| `M` | Mute / unmute |
| `ESC` | Back to menu (quit from menu) |
| `R` | Restart from the game-over screen |

## Running the game

```bash
# from the project root (D:\Code\qwen4_basalt_testing)
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Or without activating the venv:

```bash
.venv\Scripts\python main.py
```

## Running the tests

Headless smoke tests drive the real game loop (SDL dummy drivers),
including a 60-second bot-played run:

```bash
.venv\Scripts\python tests\smoke_test.py
```

## Project layout

```
main.py               # entry point
flappy/
  constants.py        # every tunable value (physics, layout, palette flags)
  art.py              # procedural pixel-art asset generation + pixel text
  audio.py            # chiptune synthesiser (SFX + music loop)
  entities.py         # Bird, PipePair/PipeManager, Ground, Scenery
  game.py             # state machine, input, HUD, main loop
tests/
  smoke_test.py       # headless smoke tests incl. bot play
best_score.json       # created at runtime (best score)
```

## Tuning the game

Balance lives in `flappy/constants.py`: gravity, flap impulse, pipe speed,
gap size, spacing, medal thresholds, scanline toggle (`CRT_SCANLINES`),
music tempo (`BPM`) — change a number, the game follows.