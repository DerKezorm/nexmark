"""What a watcher is told to look for, as a list's defaults (MARK-2 AC-1, AC-12) and an entry's watchers (MARK-3)
carry it. The watching itself comes with MARK-5; here is only the shape, checked the same way everywhere.

A spec is a dict:

- ``kind``: ``any`` (every change), ``price``, ``word_appears`` or ``word_gone``.
- ``every``: ``15m``, ``1h``, ``6h`` (the default), ``1d`` or ``7d``; never shorter than the server's shortest beat
  (MARK-18 AC-1). A spec stored before the operator raised it runs at the shortest one (MARK-18 EC-2,
  ``effective_every``).
- ``price_when`` (price only): ``changes``, ``falls`` (the default) or ``below`` with ``target`` (a number).
- ``words`` (word kinds only): one or more words, blanks at the ends gone; any of them counts ("oder").
- ``area`` (MARK-5 AC-8): ``{"selector": <CSS selector>, "name": <name>}``; only this part of the page counts. Chosen
  by a click into the screenshot or, with MARK-13, on the page itself through the extension.
- ``exclusions`` (MARK-5 AC-3): parts of the page that never count, each ``{"selector", "name"}``.
- ``threshold`` (every change only, MARK-5 AC-3): a change counts from this share of changed text on (1 to 99 %).
"""

from __future__ import annotations

import math
from typing import Any

from sqlalchemy.orm import Session

from . import settings_service

KINDS = ("any", "price", "word_appears", "word_gone")
EVERY = ("15m", "1h", "6h", "1d", "7d")
EVERY_MINUTES = {"15m": 15, "1h": 60, "6h": 360, "1d": 1440, "7d": 10080}
DEFAULT_EVERY = "6h"
PRICE_WHEN = ("changes", "falls", "below")
#: The shortest beats an operator may set (MARK-18 AC-1): only raising, never below 15 minutes.
SHORTEST = ("15m", "30m", "1h")
SHORTEST_MINUTES = {"15m": 15, "30m": 30, "1h": 60}
#: How many watchers a list's defaults or an entry may have.
MOST = 10
WORD_MAX = 100
SELECTOR_MAX = 500
AREA_NAME_MAX = 60
EXCLUSIONS_MOST = 20


class SpecError(ValueError):
    """A spec that cannot be stored; ``field`` names what is wrong."""

    def __init__(self, field: str) -> None:
        super().__init__(field)
        self.field = field


def shortest(db: Session) -> str:
    value = str(settings_service.get(db, "shortest_interval") or "15m")
    return value if value in SHORTEST else "15m"


def allowed_every(db: Session) -> list[str]:
    """The beats a watcher may be set to on this server, the shortest first (MARK-5 AC-6)."""
    floor = SHORTEST_MINUTES[shortest(db)]
    return [every for every in EVERY if EVERY_MINUTES[every] >= floor]


def effective_every(db: Session, every: str) -> str:
    """The beat a stored spec runs at: its own, or the shortest allowed when the operator raised it since (MARK-18
    EC-2)."""
    allowed = allowed_every(db)
    return every if every in allowed else allowed[0]


def clean(db: Session, raw: Any) -> dict[str, Any]:
    """One spec as stored, or ``SpecError``."""
    if not isinstance(raw, dict):
        raise SpecError("watcher")
    kind = raw.get("kind")
    if kind not in KINDS:
        raise SpecError("kind")
    every = raw.get("every") or DEFAULT_EVERY
    if every not in EVERY:
        raise SpecError("every")
    if every not in allowed_every(db):
        raise SpecError("every_too_short")
    spec: dict[str, Any] = {"kind": kind, "every": every}
    if kind == "price":
        when = raw.get("price_when") or "falls"
        if when not in PRICE_WHEN:
            raise SpecError("price_when")
        spec["price_when"] = when
        if when == "below":
            target = raw.get("target")
            if isinstance(target, bool) or not isinstance(target, int | float) or not math.isfinite(target) \
                    or target < 0:
                raise SpecError("target")
            spec["target"] = target
    if kind in ("word_appears", "word_gone"):
        words = raw.get("words")
        if not isinstance(words, list):
            raise SpecError("words")
        found = [str(word).strip() for word in words if isinstance(word, str) and str(word).strip()]
        if not found or any(len(word) > WORD_MAX for word in found) or len(found) > MOST:
            raise SpecError("words")
        spec["words"] = found
    area = raw.get("area")
    if area is not None:
        spec["area"] = _part(area, "area")
    exclusions = raw.get("exclusions")
    if exclusions:
        if not isinstance(exclusions, list) or len(exclusions) > EXCLUSIONS_MOST:
            raise SpecError("exclusions")
        spec["exclusions"] = [_part(item, "exclusions") for item in exclusions]
    threshold = raw.get("threshold")
    if threshold not in (None, 0) and kind == "any":
        if isinstance(threshold, bool) or not isinstance(threshold, int | float) or not 1 <= threshold <= 99:
            raise SpecError("threshold")
        spec["threshold"] = int(threshold)
    return spec


def _part(raw: Any, field: str) -> dict[str, str]:
    """An area or an exclusion: a CSS selector and a name."""
    if not isinstance(raw, dict):
        raise SpecError(field)
    selector = " ".join(str(raw.get("selector") or "").split())
    name = " ".join(str(raw.get("name") or "").split())
    if not selector or len(selector) > SELECTOR_MAX or len(name) > AREA_NAME_MAX:
        raise SpecError(field)
    if field == "area" and not name:
        raise SpecError("area_name")
    return {"selector": selector, "name": name}


def clean_all(db: Session, raw: Any) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > MOST:
        raise SpecError("watchers")
    return [clean(db, item) for item in raw]


def shown(db: Session, specs: Any) -> list[dict[str, Any]]:
    """The specs as the page shows them: each with the beat it runs at."""
    out = []
    for spec in specs or []:
        if isinstance(spec, dict) and spec.get("kind") in KINDS:
            out.append({**spec, "every": effective_every(db, str(spec.get("every") or DEFAULT_EVERY))})
    return out
