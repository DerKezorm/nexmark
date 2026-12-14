"""The words of a notice (MARK-8): the sentence of an event in the person's language (the same as the page says it,
``watchers/sentence.ts``), and what a single notice, a bundle, the daily and the weekly one say by mail, ntfy and
nexsift. Everything a page, a list or a person wrote is only text here: the mail's HTML escapes it (EC-8).
"""

from __future__ import annotations

import html
from dataclasses import dataclass, field
from datetime import datetime, tzinfo
from typing import Any

from ..vendor import nexpost
from . import texts

ISO = {"€": "EUR", "$": "USD", "£": "GBP", "CHF": "CHF"}
_BEFORE = {"en": {"€", "$", "£"}}


@dataclass
class Notice:
    """One notice, ready for every way: ``title`` and ``message`` for ntfy and nexsift (and the mail's subject),
    ``url`` where a tap leads, the mail's ``text`` and ``body`` (HTML inside the mail module's frame)."""

    title: str
    message: str
    url: str
    priority: int
    subject: str
    text: str
    body: str
    paragraphs: list[str] = field(default_factory=list)
    unsubscribe: str = ""
    unsubscribe_page: str = ""


def words(language: str) -> dict[str, Any]:
    return texts.words(language)["notify"]


def _plural(said: dict[str, Any], key: str, count: int, **values: object) -> str:
    form = said.get(f"{key}_one" if count == 1 else f"{key}_other", said.get(key, ""))
    return texts.fill(str(form), count=count, **values)


def _number(value: float, language: str) -> str:
    whole = float(value).is_integer()
    text = f"{value:,.0f}" if whole else f"{value:,.2f}"
    if texts.language_of(language) == "de":
        text = text.replace(",", "\0").replace(".", ",").replace("\0", ".")
    return text


def money(value: Any, currency: str, language: str) -> str:
    """"1.240 €", "€1,240", "CHF 1,240": whole amounts without cents, like the page."""
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return ""
    number = _number(amount, language)
    sign = currency or "€"
    if texts.language_of(language) == "en":
        return f"{sign}{number}" if sign in _BEFORE["en"] else f"{sign} {number}"
    return f"{number} {sign}"


def percent(value: Any) -> str:
    try:
        share = float(value)
    except (TypeError, ValueError):
        share = 0.0
    shown = f"{abs(share):g}"
    return f"{'−' if share < 0 else '+'}{shown} %"


def sentence(kind: str, values: dict[str, Any] | None, language: str, at: datetime | None = None) -> str:
    """The sentence of an event: what a watcher found, a page dead or back, an area missing."""
    said = words(language)["sentence"]
    sentence_ = values or {}
    key = str(sentence_.get("key") or "")
    data = sentence_.get("values") or {}
    area = str(data.get("area") or "")
    currency = str(data.get("currency") or "€")
    if kind == "dead":
        reason = str(data.get("reason") or "")
        status = reason.removeprefix("http_") if reason.startswith("http_") else ""
        days = 0
        since = data.get("since")
        if isinstance(since, str) and at is not None:
            try:
                start = datetime.fromisoformat(since)
                when = at if at.tzinfo else at.replace(tzinfo=start.tzinfo)
                days = max(0, int((when - start).total_seconds() // 86400))
            except ValueError:
                days = 0
        form = "deadStatus" if status else "deadSilent"
        return texts.fill(str(said[f"{form}Today"]), status=status) if days == 0 else _plural(said, form, days,
                                                                                               status=status)
    if kind == "back":
        days = round(float(data.get("seconds") or 0) / 86400)
        return _plural(said, "back", days) if days >= 1 else str(said["backShort"])
    if kind == "area_missing":
        return str(said["area_missing"])
    if key == "paragraphs":
        parts = []
        if data.get("changed"):
            parts.append(_plural(said, "changed", int(data["changed"])))
        if data.get("added"):
            parts.append(texts.fill(said["added"], count=int(data["added"])))
        if data.get("removed"):
            parts.append(texts.fill(said["removed"], count=int(data["removed"])))
        text = ", ".join(parts) or str(said["change"])
        return texts.fill(said["areaPrefix"], area=area, text=text) if area else text
    if key in ("price_down", "price_up"):
        text = texts.fill(said[key], old=money(data.get("old"), currency, language),
                          new=money(data.get("new"), currency, language), percent=percent(data.get("percent")))
        return texts.fill(said["areaPrefix"], area=area, text=text) if area else text
    if key == "price_below":
        return texts.fill(said[key], target=money(data.get("target"), currency, language),
                          new=money(data.get("new"), currency, language))
    if key in ("word_appears", "word_gone"):
        text = texts.fill(said[key], word=str(data.get("word") or ""))
        return texts.fill(said["inArea"], area=area, text=text) if area else text
    if key == "file_changed":
        return str(said["file_changed"])
    return str(said["change"])


def price_lines(values: dict[str, Any] | None, language: str) -> list[tuple[str, str]]:
    """The short diff of a price: ``("-", "1.240 €")``, ``("+", "1.090 €")``; else none."""
    data = (values or {}).get("values") or {}
    key = str((values or {}).get("key") or "")
    if key not in ("price_down", "price_up", "price_below"):
        return []
    currency = str(data.get("currency") or "€")
    old = data.get("old", data.get("target"))
    return [("-", money(old, currency, language)), ("+", money(data.get("new"), currency, language))]


def moment(language: str, at: datetime, zone: tzinfo) -> str:
    return nexpost.letters.moment(texts.language_of(language), at, zone)


# --- Mail HTML --------------------------------------------------------------------------------------------------------


def esc(text: object) -> str:
    return html.escape(str(text), quote=True)


def button(label: str, url: str, *, quiet: bool = False) -> str:
    colour = "#ffffff;background:#2346c8" if not quiet else "#1f3fb3;background:#eef1fb"
    return (f'<a href="{esc(url)}" style="display:inline-block;margin:4px 8px 4px 0;padding:9px 14px;'
            f'border-radius:8px;text-decoration:none;font-weight:600;color:{colour}">{esc(label)}</a>')


def diff_html(lines: list[tuple[str, str]]) -> str:
    if not lines:
        return ""
    rows = []
    for sign, text in lines:
        if sign == "-":
            rows.append(f'<div style="color:#b42318;text-decoration:line-through">− {esc(text)}</div>')
        else:
            rows.append(f'<div style="color:#067647;text-decoration:underline">+ {esc(text)}</div>')
    return ('<div style="margin:12px 0;padding:10px 12px;border-radius:8px;background:#f6f7f9;'
            'font-family:ui-monospace,Menlo,Consolas,monospace;font-size:13px;word-break:break-word">'
            + "".join(rows) + "</div>")


def diff_text(lines: list[tuple[str, str]]) -> list[str]:
    return [f"{'−' if sign == '-' else '+'} {text}" for sign, text in lines]


def links_html(links: list[tuple[str, str]]) -> str:
    shown = [f'<a href="{esc(url)}" style="color:#6b7280">{esc(label)}</a>' for label, url in links if url]
    if not shown:
        return ""
    return ('<p style="margin:18px 0 0;font-size:12px;color:#6b7280;line-height:1.7;word-break:break-word">'
            + " · ".join(shown) + "</p>")


def links_text(links: list[tuple[str, str]]) -> list[str]:
    return [f"{label}: {url}" for label, url in links if url]
