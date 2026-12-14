"""The text of a page, by rules (MARK-4): what a person reads, without scripts, styles, the head, templates and frames,
and without the cookie questions of the common consent tools (AC-9). Blocks become paragraphs, one per line, blanks
inside a line collapse. Nothing here runs the page; the browser (``services/browser``) brings its own text.

``looks_empty`` tells a page whose content only JavaScript makes (AC-2): fewer than ``EMPTY_BELOW`` characters of text
while the page has scripts.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

from ..models_archive import TEXT_MOST

EMPTY_BELOW = 200

#: Elements whose content is never text.
_SKIP = {"script", "style", "noscript", "template", "head", "svg", "iframe", "object", "embed", "canvas", "math",
         "select", "datalist", "dialog"}
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
#: Elements that start a new paragraph.
_BLOCK = {"address", "article", "aside", "blockquote", "body", "dd", "details", "div", "dl", "dt", "fieldset",
          "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main",
          "nav", "ol", "p", "pre", "section", "summary", "table", "tbody", "td", "th", "thead", "tfoot", "tr", "ul",
          "caption", "label", "legend", "option", "button"}

#: Ids and classes of the cookie questions of common consent tools (AC-9); the browser hides the same.
CONSENT = re.compile(
    r"(cookie|consent|gdpr|onetrust|didomi|usercentrics|cookiebot|cybotcookiebot|qc-cmp|truste|trustarc|borlabs|"
    r"klaro|sp_message|cky-|cmplz|cc-window|cc_banner|cmpbox|cmpwrapper|uc-banner|tarteaucitron|iubenda|"
    r"privacy-?banner|eu-?cookie|osano|termly)",
    re.IGNORECASE,
)


def _hidden(attrs: dict[str, str]) -> bool:
    style = attrs.get("style", "").replace(" ", "").lower()
    return "hidden" in attrs or attrs.get("aria-hidden", "").lower() == "true" or "display:none" in style \
        or "visibility:hidden" in style


def _consent(attrs: dict[str, str]) -> bool:
    marks = " ".join((attrs.get("id", ""), attrs.get("class", ""), attrs.get("aria-label", ""),
                      attrs.get("data-nosnippet", "")))
    return bool(CONSENT.search(marks)) if marks.strip() else False


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.size = 0
        #: Skipping an element and what is inside it: its name and how deep the same name is nested.
        self.skip_tag = ""
        self.skip_depth = 0
        self.scripts = 0

    def _break(self) -> None:
        self.parts.append("\n")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "script":
            self.scripts += 1
        if self.skip_tag:
            if tag == self.skip_tag and tag not in _VOID:
                self.skip_depth += 1
            return
        values = {name.lower(): (value or "") for name, value in attrs}
        if tag in _SKIP or (tag not in _VOID and tag not in ("html", "body") and (_hidden(values) or _consent(values))):
            if tag not in _VOID:
                self.skip_tag, self.skip_depth = tag, 1
            return
        if tag == "br" or tag in _BLOCK:
            self._break()
        elif tag == "img" and values.get("alt", "").strip():
            self.parts.append(" " + values["alt"].strip() + " ")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if self.skip_tag:
            if tag == self.skip_tag:
                self.skip_depth -= 1
                if self.skip_depth <= 0:
                    self.skip_tag = ""
            return
        if tag in _BLOCK:
            self._break()

    def handle_data(self, data: str) -> None:
        if self.skip_tag or self.size > TEXT_MOST:
            return
        self.parts.append(data)
        self.size += len(data)


def tidy(text: str) -> str:
    """Lines with their blanks collapsed, empty lines gone, at most ``TEXT_MOST`` characters."""
    lines = (" ".join(line.split()) for line in text.replace("\r", "\n").split("\n"))
    return "\n".join(line for line in lines if line)[:TEXT_MOST]


def extract(html: str) -> tuple[str, int]:
    """The text of an HTML page and the number of its scripts."""
    parser = _Text()
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # noqa: BLE001, S110 (a broken page gives what was read so far)
        pass
    return tidy("".join(parser.parts)), parser.scripts


def looks_empty(text: str, scripts: int) -> bool:
    """Whether a page loaded simply stays empty because JavaScript makes its content (AC-2)."""
    return len(text) < EMPTY_BELOW and scripts > 0
