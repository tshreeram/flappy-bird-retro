"""Daily challenge support: date-seeded runs and shareable codes.

Everyone who plays on the same calendar day gets the same run - the
seed is derived directly from the date, so no shared server state is
needed.  The result code encodes the day and the score in characters
the game's 5x7 font can render, so a result can be shared by reading
it aloud and compared by hand.
"""
from __future__ import annotations

import datetime
import random

B36_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
CODE_PREFIX = "FB"


def today() -> datetime.date:
    return datetime.date.today()


def daily_seed(day: datetime.date) -> int:
    """Integer seed for a day's run: the date as YYYYMMDD."""
    return int(day.strftime("%Y%m%d"))


def seed_rng(day: datetime.date) -> random.Random:
    return random.Random(daily_seed(day))


def base36(n: int) -> str:
    if n == 0:
        return "0"
    digits = []
    while n:
        digits.append(B36_ALPHABET[n % 36])
        n //= 36
    return "".join(reversed(digits))


def result_code(score: int, day: datetime.date) -> str:
    """Shareable code for a daily run, e.g. ``FB-20261224-9N``."""
    return f"{CODE_PREFIX}-{day:%Y%m%d}-{base36(score)}"
