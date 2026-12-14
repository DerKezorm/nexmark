"""The worker of imports and exports (MARK-15, MARK-16): one thread works off one step after the other, so a large
import or export never holds a request and the app stays usable (MARK-15 EC-4, MARK-16 EC-11).

Each part adds a step function to ``STEPS`` (answers whether it did something) and may add a function to ``AT_START``
(what a restart left half: an import goes on, an export that was being written failed). ``wake`` starts the next round
at once; ``run_pending`` does everything that waits (the tests).
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable

logger = logging.getLogger("nexmark.transfer")

STEPS: list[Callable[[], bool]] = []
AT_START: list[Callable[[], None]] = []
WAIT_SECONDS = 30.0

_wake = threading.Event()
_lock = threading.Lock()


def wake() -> None:
    _wake.set()


def run_pending(most: int = 100_000) -> int:
    """Every step that waits, one after the other; answers how many were done."""
    done = 0
    with _lock:
        while done < most:
            did = False
            for step in STEPS:
                try:
                    did = step() or did
                except Exception:
                    logger.exception("A step of an import or export failed")
                if did:
                    break
            if not did:
                return done
            done += 1
    return done


def at_start() -> None:
    for hook in AT_START:
        try:
            hook()
        except Exception:
            logger.exception("Tidying imports or exports at the start failed")


def _round(stop: asyncio.Event) -> None:
    with _lock:
        while not stop.is_set():
            did = False
            for step in STEPS:
                try:
                    did = step() or did
                except Exception:
                    logger.exception("A step of an import or export failed")
                if did:
                    break
            if not did:
                return


async def run_forever(stop: asyncio.Event) -> None:
    await asyncio.to_thread(at_start)
    while not stop.is_set():
        await asyncio.to_thread(_round, stop)
        await asyncio.to_thread(_wake.wait, WAIT_SECONDS)
        _wake.clear()
