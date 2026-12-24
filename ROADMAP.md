# Roadmap

Single source of truth for feature scope. This list was given by the user and
recorded verbatim on 2026-12-24, after a session compaction had lost it and
the agent reconstructed the wrong scope from its summary. Read this file
before answering "what's left" or planning a batch. Do not reconstruct the
feature list from session memory.

Status updates ship with the work: each row gains its commit when it lands.

## Quick wins (hours each)

| # | Feature | What it does | Status |
|---|---------|--------------|--------|
| 1 | Difficulty ramp + modes | Speed and gap-shrink with score, like the original. Plus Chill/Normal/Insane select on the menu | shipped `f583029` |
| 2 | Day/night cycle | Sky palette shifts every 10 points (you're already on a PICO-8 palette) | shipped `69b8f1e`, random weighted start `275910d` |
| 3 | Juice pass | Feather burst on death, hit-stop, coin sparkles, screen shake | shipped `9dc4287` |
| 4 | Local top-10 table | Replace the single best score with a dated leaderboard | shipped `1374dd8` |
| 5 | Gamepad support | D-pad/stick to flap, start button | shipped `d05f8e1` |
| 6 | GitHub Actions CI | Smoke tests run on every push. Your gh token already has the workflow scope | shipped `04b4a02`, `e0bc97c`; green run 51538917671 |

## Medium (a day each)

| # | Feature | What it does | Status |
|---|---------|--------------|--------|
| 7 | Coins + skins | Coins float in pipe gaps, currency buys bird skins (palette swaps, hats) | shipped `e7fe27f`, `ac2dc6d`, preview fix `9abf54c` |
| 8 | Power-ups | Shield (survive one hit), slow-mo, double score | shipped `7195883` |
| 9 | Pipe variety | Oscillating pipes, drifting gaps at high scores | shipped `6a9a79c` |
| 10 | More music | Menu theme + an intensity layer that kicks in at high scores. audio.py is a synth, so new tracks are cheap | shipped `759a279`; menu rms=800/crest=10.17, intense rms=1305/crest=10.23 |
| 11 | Achievements + stats | First flight, near misses, total pipes passed, playtime | shipped `1cb2c6e` |

## Big (weekend projects)

| # | Feature | What it does | Status |
|---|---------|--------------|--------|
| 12 | Daily challenge | Date-seeded RNG so everyone gets the same run, shareable result code | shipped `e9f1d08` |
| 13 | Ghost replay | Record inputs, race your best run as a ghost | shipped `62dfa36` |
| 14 | PyInstaller exe | Shareable with non-programmers, no venv needed | shipped `facc51a`; dist/FlappyBird.exe 24.5 MiB, selftest exit 0 |

Also shipped outside this list, from playtest feedback: in-world coin draw
fix, skin-menu wallet and NEED notice, music calm-down, white death flash
removal, tonal UI cues, gate flake fix, pause-overlay volume and brightness
settings (`521a974`, `275910d`).