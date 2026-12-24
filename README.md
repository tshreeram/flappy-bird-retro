# FLAPPY BIRD — Retro Edition

[![CI](https://github.com/tshreeram/flappy-bird-retro/actions/workflows/ci.yml/badge.svg)](https://github.com/tshreeram/flappy-bird-retro/actions/workflows/ci.yml)

A retro Flappy Bird clone in pygame: chunky pixel-art sprites, a PICO-8
palette, CRT scanlines, an original chiptune soundtrack and 8-bit SFX.
All graphics and audio are generated procedurally at runtime, so the
repository ships with zero binary assets.

## Requirements

- Python 3 with `pygame` and `numpy` (see `requirements.txt`)
- The project virtualenv: `./.venv` (`.\.venv\Scripts\python.exe` on Windows)

## Running the game

From the project root:

```bash
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Or without activating the venv:

```bash
.venv\Scripts\python main.py
```

## Building the exe

Players need no Python and no venv: `dist\FlappyBird.exe` is a one-file
build with pygame, numpy and the Python runtime inside.

To rebuild on Windows, from the repo root:

```bash
.venv\Scripts\python -m pip install pyinstaller
.venv\Scripts\python -m PyInstaller flappy.spec --noconfirm
```

The spec is `flappy.spec`; the output is `dist\FlappyBird.exe`
(windowed, no console). Check a build headlessly:

```bash
dist\FlappyBird.exe --selftest
```

It drives the real game for 3 simulated seconds with the SDL dummy
drivers, writes a PASS/FAIL line to `flappy_selftest.txt` next to the
exe (a windowed build has no console, but it also prints when one is
attached), and exits 0 on PASS. `python main.py --selftest` runs the
same check from source.

## Controls

| Input | Action |
|---|---|
| `SPACE` / `W` / left click | Flap; advance menus and restart |
| `UP` / `DOWN` (title screen) | Cycle bird skins — an unowned skin is auto-bought when affordable, otherwise skipped |
| `UP` | Flap during play |
| `LEFT` / `RIGHT` (title screen) | Switch difficulty: CHILL / NORMAL / INSANE |
| `P` | Pause / resume |
| `M` | Mute / unmute |
| `ESC` | Back to menu (quit from menu) |
| `R` | Restart from the game-over screen |

## Features

- **Difficulty ramp** — pipes speed up and gaps narrow as your score
  climbs, clamped per mode; the selected mode persists between sessions.
- **Day/night cycle** — every 10 points the sky eases through day, dusk,
  night and dawn; stars and a moon appear at night.
- **Coins** — spawn in pipe gaps on about 35% of pipes; fly into them to
  collect. Your wallet persists between sessions.
- **Bird skins** — five skins: CLASSIC (free), SHADOW (25), ROBIN (50),
  GOLD (100) and MINT (150) coins. Cycle and buy them on the title screen.
- **Scoring and medals** — one point per pipe passed; bronze / silver /
  gold / platinum medals at 10 / 20 / 30 / 40. Your best score is kept.
- **Juice** — feather bursts on death, sparkles on coin pickup, puffs on
  flap, and a hit-stop freeze plus screen shake on death.

## Save file

`best_score.json` is created at runtime and holds your best score,
difficulty mode, coin wallet, owned skins and selected skin. Delete it to
reset.

## Tests

Headless suites (SDL dummy drivers) drive the real game code:

```bash
.venv\Scripts\python tests\smoke_test.py   # smoke suite incl. bot play
.venv\Scripts\python tests\test_juice.py   # particle system
.venv\Scripts\python tests\test_skins.py   # skins and profile
```

All three must pass.

## Project layout

```
main.py               # entry point
flappy/
  game.py             # state machine, input, HUD, main loop
  entities.py         # bird, pipes, coins, ground, scenery
  art.py              # procedural pixel-art generation + pixel text
  audio.py            # chiptune synthesiser (SFX + music loop)
  constants.py        # every tunable value (physics, difficulty, palette)
  daynight.py         # score-driven sky phases
  particles.py        # particle system (feathers, sparkles, puffs)
  skins.py            # bird skins and profile persistence
tests/
  smoke_test.py       # headless smoke suite incl. a 60-second bot run
  test_juice.py       # particle-system unit tests
  test_skins.py       # skin and profile unit tests
best_score.json       # created at runtime (progress / settings)
```

## Tuning

Balance lives in `flappy/constants.py`: gravity, flap impulse, per-mode
difficulty presets, coin spawn chance, medal thresholds, the scanline
toggle and music tempo — change a number, the game follows.