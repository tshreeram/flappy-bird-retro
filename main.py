#!/usr/bin/env python3
"""FLAPPY BIRD - retro edition.

Launch the game with:

    python main.py

Verify a build headlessly with:

    python main.py --selftest

Requires the dependencies listed in ``requirements.txt``
(recommended: run inside the project's virtual environment).
"""
import os
import sys
from pathlib import Path

_SELFTEST = "--selftest" in sys.argv
if _SELFTEST:
    # Must be set before pygame is imported, which flappy.game does.
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    os.environ["SDL_AUDIODRIVER"] = "dummy"

from flappy.game import main  # noqa: E402

SELFTEST_FRAMES = 360  # 3 simulated seconds at C.FPS


def _report(msg: str) -> None:
    """Print when a console exists and always write the result beside the
    entry point: windowed builds have sys.stdout == None on Windows."""
    try:
        out = Path(sys.argv[0]).resolve().parent / "flappy_selftest.txt"
        out.write_text(msg + "\n", encoding="utf-8")
    except OSError:
        pass
    if sys.stdout is not None:
        print(msg)


def _selftest() -> int:
    """Drive the real Game headlessly and report the observed state."""
    import traceback

    ok = False
    try:
        import random
        import tempfile

        import pygame
        from flappy import constants as C
        from flappy.game import Game, State

        tmp = Path(tempfile.mkdtemp(prefix="flappy_selftest_"))
        C.BEST_SCORE_FILE = tmp / "best_score.json"

        try:
            g = Game()
            g.pipes.rng = random.Random(1234)
            g.action()  # MENU -> READY
            g.action()  # READY -> PLAYING (applies a flap)

            frames = 0
            while frames < SELFTEST_FRAMES and g.state is State.PLAYING:
                # Same steering as the smoke-test bot: aim at the pipe that
                # can still hit the bird, else the next one ahead; the safe
                # band is gap_center +/- 20 px, so flap at +12.
                threat = [p for p in g.pipes.pairs
                          if p.x + C.PIPE_W / 2 > C.BIRD_X - C.BIRD_HITBOX_R]
                ahead = [p for p in g.pipes.pairs if p.x > C.BIRD_X]
                candidates = sorted(threat or ahead, key=lambda p: p.x)
                target = (candidates[0].gap_center if candidates
                          else C.START_Y)
                if g.bird.y > target + 12.0:
                    g.bird.flap()
                g.update(C.PHYSICS_STEP)
                frames += 1

            ok = g.state is State.PLAYING
            msg = (
                f"{'PASS' if ok else 'FAIL'} selftest frames={frames} "
                f"state={g.state.name} score={g.score} best={g.best} "
                f"bird_y={g.bird.y:.1f} profile={tmp.name}"
            )
        finally:
            pygame.quit()
    except BaseException:
        msg = "FAIL selftest\n" + traceback.format_exc()

    _report(msg)
    return 0 if ok else 1


if __name__ == "__main__":
    if _SELFTEST:
        sys.exit(_selftest())
    main()
