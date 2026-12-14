"""The server's clock. Every deadline of nexmark goes by it (the check of a watcher falls due, the trash empties, a
version passes its keeping), and a test moves it instead of waiting (``shift``, ``reset``): a day passes at once.

Nothing outside the tests moves it; ``now`` is the system's time in UTC then.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

_offset = timedelta(0)


def now() -> datetime:
    return datetime.now(UTC) + _offset


def shift(delta: timedelta) -> None:
    """The clock runs on from ``delta`` later (the tests)."""
    global _offset
    _offset += delta


def reset() -> None:
    global _offset
    _offset = timedelta(0)
