"""The search line with operators (MARK-29): words, "word groups" in quotation marks, a minus in front of anything, and
operators ``key:value`` in German and English. Everything holds at once (AND); there is no OR and no brackets.

``parse`` cuts the line into tokens. The page has the same parser in ``frontend/src/search/operators.ts`` (for the
suggestions and the marks under the field): ``tests/test_mark29.py`` writes the answers of this one for a list of
lines into ``frontend/src/search/operators.vectors.json`` and the page's test reads them, so the two cannot part.

A word with a colon whose front is no operator stays a word (``https://example.com``, ``10:30``, EC-1). An operator
with a value it does not know, or without one, has no effect and carries ``problem`` (``value`` or ``date``, EC-2).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

#: The line is cut to this many characters and this many operators; words and word groups count apart, with the same
#: number (EC-8).
LINE_MOST = 500
OPERATORS_MOST = 20
TERMS_MOST = 20

#: The key words, German and English, and what they mean.
KEYS: dict[str, str] = {
    "tag": "tag",
    "liste": "list", "list": "list",
    "site": "site",
    "ist": "is", "is": "is",
    "hat": "has", "has": "has",
    "vor": "before", "before": "before",
    "nach": "after", "after": "after",
}
#: The words of the German side (the rest is English, "tag" and "site" are both).
GERMAN_KEYS = ("liste", "ist", "hat", "vor", "nach")

IS_VALUES: dict[str, str] = {
    "tot": "dead", "dead": "dead",
    "angeheftet": "pinned", "pinned": "pinned",
    "ungelesen": "unread", "unread": "unread",
    "beobachtet": "watched", "watched": "watched",
    "geändert": "changed", "geaendert": "changed", "geandert": "changed", "changed": "changed",
    "datei": "file", "file": "file",
}
HAS_VALUES: dict[str, str] = {
    "preis": "price", "price": "price",
    "notiz": "note", "note": "note",
    "markierung": "highlight", "highlight": "highlight",
    "tag": "tag",
}

_ISO_DAY = re.compile(r"([0-9]{4})-([0-9]{1,2})-([0-9]{1,2})")
_GERMAN_DAY = re.compile(r"([0-9]{1,2})\.([0-9]{1,2})\.([0-9]{4})")
_MONTH = re.compile(r"([0-9]{4})-([0-9]{1,2})")
_YEAR = re.compile(r"([0-9]{4})")


@dataclass
class Token:
    """One piece of the line. ``kind``: ``word``, ``phrase`` or ``op``; ``key`` the operator's meaning (``tag``,
    ``list``, ``site``, ``is``, ``has``, ``before``, ``after``), ``word`` the key word as written (small letters);
    ``value`` as written (for ``is``/``has`` the meaning, for dates the first day ``YYYY-MM-DD`` in ``norm``);
    ``start``/``end`` its place in the (cut) line, the minus included."""

    kind: str
    value: str
    neg: bool
    start: int
    end: int
    key: str = ""
    word: str = ""
    norm: str = ""
    problem: str = ""

    @property
    def active(self) -> bool:
        return not self.problem

    def plain(self) -> dict:
        return {"kind": self.kind, "value": self.value, "neg": self.neg, "start": self.start, "end": self.end,
                "key": self.key, "word": self.word, "norm": self.norm, "problem": self.problem}


def _read_quoted(line: str, at: int) -> tuple[str, int]:
    """The text from the quotation mark at ``at`` to the next one, or to the end of the line (EC-5); and where it
    ends."""
    close = line.find('"', at + 1)
    if close < 0:
        return line[at + 1:], len(line)
    return line[at + 1:close], close + 1


def first_day(value: str) -> str:
    """The first day of the time written as ``2026-12-13``, ``13.12.2026``, ``2026-12`` or ``2026``, as
    ``YYYY-MM-DD``; "" for anything else (AC-5)."""
    value = value.strip()
    try:
        if found := _ISO_DAY.fullmatch(value):
            return date(int(found[1]), int(found[2]), int(found[3])).isoformat()
        if found := _GERMAN_DAY.fullmatch(value):
            return date(int(found[3]), int(found[2]), int(found[1])).isoformat()
        if found := _MONTH.fullmatch(value):
            return date(int(found[1]), int(found[2]), 1).isoformat()
        if found := _YEAR.fullmatch(value):
            return date(int(found[1]), 1, 1).isoformat()
    except ValueError:
        return ""
    return ""


def _judge(token: Token) -> None:
    value = token.value.strip()
    if token.key in ("tag", "list", "site"):
        token.problem = "" if value else "value"
    elif token.key == "is":
        token.norm = IS_VALUES.get(value.lower(), "")
        token.problem = "" if token.norm else "value"
    elif token.key == "has":
        token.norm = HAS_VALUES.get(value.lower(), "")
        token.problem = "" if token.norm else "value"
    else:
        token.norm = first_day(value)
        token.problem = "" if token.norm else "date"


def parse(raw: str) -> list[Token]:
    """The tokens of the line, in order (AC-1 to AC-6, EC-1, EC-2, EC-5, EC-8)."""
    line = (raw or "")[:LINE_MOST]
    tokens: list[Token] = []
    operators = terms = 0
    at = 0
    while at < len(line):
        if line[at].isspace():
            at += 1
            continue
        start = at
        neg = line[at] == "-" and at + 1 < len(line) and not line[at + 1].isspace()
        if neg:
            at += 1
        token: Token | None
        if line[at] == '"':
            value, at = _read_quoted(line, at)
            token = Token("phrase", value, neg, start, at) if value.strip() else None
        else:
            end = at
            while end < len(line) and not line[end].isspace():
                end += 1
            word = line[at:end]
            colon = word.find(":")
            front = word[:colon].lower() if colon > 0 else ""
            if front in KEYS:
                value_at = at + colon + 1
                if value_at < len(line) and line[value_at] == '"':
                    value, end = _read_quoted(line, value_at)
                else:
                    value = line[value_at:end]
                token = Token("op", value, neg, start, end, key=KEYS[front], word=front)
                _judge(token)
            elif word == "-":
                token = None
            else:
                token = Token("word", word, neg, start, end)
            at = end
        if token is None:
            continue
        if token.kind == "op":
            operators += 1
            if operators > OPERATORS_MOST:
                continue
        else:
            terms += 1
            if terms > TERMS_MOST:
                continue
        tokens.append(token)
    return tokens


def first_text(raw: str) -> str:
    """The first word or word group searched for (not negated): the places of a hit are shown for it."""
    for token in parse(raw):
        if token.kind != "op" and not token.neg:
            return token.value
    return ""


def has_list(tokens: list[Token]) -> bool:
    return any(token.kind == "op" and token.key == "list" and token.active for token in tokens)
