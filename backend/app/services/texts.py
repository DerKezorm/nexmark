"""nexmark's own words in its mails (``app/texts/<language>.json``: the data folder full, MARK-18 EC-7), and how a
mail writes a size: in the receiver's language, as the page does ("2,3 GB" in 1024s).

The frame of every mail (logo, heading, button, footer) is the shared post module's (``nexpost.app_letters``).
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

FOLDER = Path(__file__).resolve().parents[1] / "texts"
#: The languages nexmark has mail words in; any other falls back to English.
LANGUAGES = ("de", "en")


@cache
def _load(language: str) -> dict[str, Any]:
    return json.loads((FOLDER / f"{language}.json").read_text(encoding="utf-8"))


def language_of(language: str) -> str:
    code = (language or "").split("-")[0].lower()
    return code if code in LANGUAGES else "en"


def words(language: str) -> dict[str, Any]:
    return _load(language_of(language))


def size(count: int, language: str) -> str:
    """Bytes as the page writes them (``lib/format.ts``): 1024s, from MB one decimal below 100 ("2,3 GB", "780 GB")."""
    units = words(language)["units"]
    value = float(max(0, count))
    index = 0
    while value >= 1024 and index < len(units) - 1:
        value /= 1024
        index += 1
    text = f"{value:.1f}" if index >= 2 and value < 100 else f"{value:.0f}"
    text = text.removesuffix(".0")
    if language_of(language) == "de":
        text = text.replace(".", ",")
    return f"{text} {units[index]}"


def fill(text: str, **values: object) -> str:
    """``{name}`` replaced; a value in it is only text (the mail module escapes it in the HTML)."""
    for key, value in values.items():
        text = text.replace("{" + key + "}", str(value))
    return text
