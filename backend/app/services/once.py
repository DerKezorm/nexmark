"""One thing per click: a request that makes something (a list, an entry) may carry a ``key`` chosen by the page; a
second request of the same account with the same key within ``KEEP_SECONDS`` gets the thing the first one made,
never a second one (a double click, a form sent again after a lost answer; MARK-2 EC-4, MARK-3 EC-10).

nexmark runs in one process, so a lock of the process holds two such requests apart; the memory forgets a key after
``KEEP_SECONDS`` and at a restart.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

KEEP_SECONDS = 24 * 3600.0
_lock = threading.Lock()
_made: dict[tuple[str, int, str], tuple[float, int]] = {}
_held: dict[tuple[str, int, str], threading.Lock] = {}


def _tidy(now: float) -> None:
    for name in [name for name, (at, _) in _made.items() if now - at > KEEP_SECONDS]:
        _made.pop(name, None)


@contextmanager
def held(kind: str, account_id: int, key: str) -> Iterator[Callable[[], int | None]]:
    """Inside: ``found()`` answers the id made before under this key, or None. Without a key nothing is held."""
    if not key:
        yield lambda: None
        return
    name = (kind, account_id, key)
    with _lock:
        lock = _held.setdefault(name, threading.Lock())
    with lock:
        def found() -> int | None:
            with _lock:
                _tidy(time.monotonic())
                hit = _made.get(name)
            return hit[1] if hit else None

        yield found


def remember(kind: str, account_id: int, key: str, made: int) -> None:
    if key:
        with _lock:
            _made[(kind, account_id, key)] = (time.monotonic(), made)


def forget() -> None:
    """The tests."""
    with _lock:
        _made.clear()
        _held.clear()
