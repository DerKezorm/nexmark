"""Noise of a page (MARK-5 AC-3), by rules: what changes on every visit without the page changing. Dates, times,
"vor 5 Minuten" and numbers beside counting words are replaced by a mark before two texts are compared; prices stay.
"""

from __future__ import annotations

import re

_MONTHS = (r"jan(?:uar|uary)?|feb(?:ruar|ruary)?|m(?:ä|ae)rz|mar(?:ch)?|apr(?:il)?|mai|may|jun[ie]?|jul[iy]?|"
           r"aug(?:ust)?|sep(?:t(?:ember)?)?|okt(?:ober)?|oct(?:ober)?|nov(?:ember)?|dez(?:ember)?|dec(?:ember)?")
_WEEKDAYS = (r"montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|monday|tuesday|wednesday|thursday|"
             r"friday|saturday|sunday|mon|tue|wed|thu|fri|sat|sun")

_RULES: list[tuple[re.Pattern[str], str]] = [
    # Relative times: "vor 5 Minuten", "3 hours ago", "gerade eben".
    (re.compile(r"\bvor\s+(?:\d+|einer?|zwei|drei)\s+(?:sekunden?|minuten?|stunden?|tagen?|wochen?|monaten?|"
                r"jahren?)\b", re.IGNORECASE), "‹when›"),
    (re.compile(r"\b(?:\d+|an?|one)\s+(?:seconds?|minutes?|mins?|hours?|days?|weeks?|months?|years?)\s+ago\b",
                re.IGNORECASE), "‹when›"),
    (re.compile(r"\b(?:gerade eben|just now|soeben|heute|gestern|today|yesterday)\b", re.IGNORECASE), "‹when›"),
    # Dates: 12.12.2026, 12.12., 2026-12-12, 12/12/2026, 12. Dezember 2026, Dec 12, 2026, Montag.
    (re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?\b"), "‹date›"),
    (re.compile(r"\b\d{1,2}\.\s?\d{1,2}\.(?:\s?\d{2,4})?(?!\d)"), "‹date›"),
    (re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b"), "‹date›"),
    (re.compile(rf"\b\d{{1,2}}\.?\s+(?:{_MONTHS})\.?(?:\s+\d{{4}})?\b", re.IGNORECASE), "‹date›"),
    (re.compile(rf"\b(?:{_MONTHS})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?(?:\s+\d{{4}})?\b", re.IGNORECASE), "‹date›"),
    (re.compile(rf"\b(?:{_WEEKDAYS})\b\.?,?", re.IGNORECASE), "‹day›"),
    # Times: 14:02, 14:02:33, 2:05 pm, 14.02 Uhr.
    (re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\s*(?:uhr|h|[ap]\.?\s?m\.?)?(?![\d,])", re.IGNORECASE), "‹time›"),
    (re.compile(r"\b\d{1,2}\.\d{2}\s*uhr\b", re.IGNORECASE), "‹time›"),
    # Counters: a number beside a counting word ("1.234 Aufrufe", "Kommentare (12)", "views: 99", "12 online").
    (re.compile(r"\b\d[\d.,\s]*\s*(?:aufrufe|views?|besucher(?:innen)?|visitors?|kommentare?|comments?|likes?|"
                r"gefällt|shares?|geteilt|leser(?:innen)?|readers?|online|followers?|abonnenten|downloads?|"
                r"klicks?|clicks?|mal angesehen|times viewed)\b", re.IGNORECASE), "‹count›"),
    (re.compile(r"\b(?:aufrufe|views?|besucher|visitors?|kommentare|comments?|likes?|downloads?|online)\s*[:(]?\s*"
                r"\d[\d.,]*\)?", re.IGNORECASE), "‹count›"),
]


def normalize(text: str) -> str:
    """The text with its noise replaced, line by line."""
    lines = []
    for line in text.split("\n"):
        for pattern, mark in _RULES:
            line = pattern.sub(mark, line)
        lines.append(" ".join(line.split()))
    return "\n".join(line for line in lines if line)
