"""How nexmark compares words: case and accents do not count, and "ae", "oe", "ue", "ss" are the same as "ä", "ö",
"ü", "ß" (MARK-9 EC-2, MARK-5 word watchers). The search in a list (MARK-3 AC-9) and the tags (AC-15) use it.

A text is kept in two forms, folded ("Größe" -> "groesse") and bare ("grosse"); a search word is looked for in both
of its forms (``terms``), so each spelling finds the others."""

from __future__ import annotations

import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

_GERMAN = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def fold(text: str | None) -> str:
    """The text as compared: NFC, case folded, umlauts written out, other accents gone, blanks inside kept."""
    value = unicodedata.normalize("NFC", text or "").casefold().translate(_GERMAN)
    stripped = "".join(char for char in unicodedata.normalize("NFKD", value) if not unicodedata.combining(char))
    return unicodedata.normalize("NFC", stripped)


def plain(text: str | None) -> str:
    """The text with every accent gone, umlauts as their bare letter ("größe" -> "grosse"): kept next to ``fold`` in a
    search text, so a search typed without umlauts finds them as well."""
    value = unicodedata.normalize("NFC", text or "").casefold().replace("ß", "ss")
    stripped = "".join(char for char in unicodedata.normalize("NFKD", value) if not unicodedata.combining(char))
    return unicodedata.normalize("NFC", stripped)


def searchable(text: str) -> str:
    """What a search text holds: the folded text, and where it differs the plain one."""
    folded, bare = fold(text), plain(text)
    return folded if folded == bare else f"{folded}\n{bare}"


def like_pattern(term: str) -> str:
    """A ``LIKE`` pattern (escape ``\\``) that finds the folded term as plain text: ``%``, ``_`` and ``\\`` mean
    themselves (MARK-9 EC-4)."""
    folded = fold(term.strip())
    return "%" + folded.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def squeeze(text: str | None) -> str:
    """The text with every run of blanks (spaces, tabs, line breaks) as one space, the ends trimmed: a search word
    and the text it is looked for in compare like this (MARK-9 EC-4)."""
    return " ".join((text or "").split())


def terms(term: str | None) -> list[str]:
    """The forms a search word is looked for in: folded ("größe" -> "groesse") and bare ("größe" -> "grosse"), so
    every spelling finds every other (MARK-9 EC-2): "Größe" finds "Grosse", "Groesse" and "Größe", and the other way
    round. A text holds both its forms (``searchable``)."""
    squeezed = squeeze(term)
    out: list[str] = []
    for one in (fold(squeezed), plain(squeezed)):
        if one and one not in out:
            out.append(one)
    return out


_CHARS: dict[tuple[Callable[[str], str], str], str] = {}


def _one(one: Callable[[str], str], char: str) -> str:
    """``one(char)``, remembered: a page has few distinct letters, folding each once keeps a long text fast."""
    key = (one, char)
    found = _CHARS.get(key)
    if found is None:
        found = one(char)
        if len(_CHARS) < 50_000:
            _CHARS[key] = found
    return found


def _mapped(text: str, one: Callable[[str], str]) -> tuple[str, list[int]]:
    """``text`` folded char by char with ``one``, blanks squeezed, and for every char of the result the index of the
    char of ``text`` it came from."""
    out: list[str] = []
    origin: list[int] = []
    blank = True
    for index, char in enumerate(text):
        if char.isspace():
            if not blank:
                out.append(" ")
                origin.append(index)
            blank = True
            continue
        piece = _one(one, char)
        if piece:
            blank = False
        for part in piece:
            out.append(part)
            origin.append(index)
    return "".join(out), origin


@dataclass
class Spans:
    """Where a word stands in a text: ``spans`` as indexes into the text (NFC), in order and not overlapping;
    ``capped`` when there were more than the count looked for."""

    spans: list[tuple[int, int]]
    capped: bool


def spans(text: str | None, term: str, most: int = 10_000) -> Spans:
    """Every place of the word in ``text`` (up to ``most``), in one pass: the text is folded once per form, each with
    the place every char came from, and the word's forms (``terms``) are looked for in both. Linear in the length of
    the text however often the word stands there (MARK-9 AC-7)."""
    wanted = terms(term)
    if not wanted or not text:
        return Spans([], False)
    normal = unicodedata.normalize("NFC", text)
    found: list[tuple[int, int]] = []
    capped = False
    for one in (fold, plain):
        folded, origin = _mapped(normal, one)
        for form in wanted:
            position = 0
            hits = 0
            while True:
                at = folded.find(form, position)
                if at < 0:
                    break
                if hits >= most:
                    capped = True
                    break
                found.append((origin[at], origin[at + len(form) - 1] + 1))
                hits += 1
                position = at + len(form)
    found.sort()
    out: list[tuple[int, int]] = []
    end = -1
    for first, last in found:
        if first < end:
            continue
        out.append((first, last))
        end = last
    if len(out) > most:
        out, capped = out[:most], True
    return Spans(out, capped)


def locate(text: str, term: str, start: int = 0) -> tuple[int, int] | None:
    """Where the word first stands in ``text`` (at or after ``start``), as indexes into ``text`` (NFC), in any of
    its spellings (MARK-9 EC-2). None when it is not there."""
    for first, last in spans(text, term).spans:
        if first >= start:
            return first, last
    return None
