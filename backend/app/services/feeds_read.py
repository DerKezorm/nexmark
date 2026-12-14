"""Reading a feed (MARK-30): RSS 2.0, RSS 1.0 (RDF) and Atom into a title and its articles, and the feeds a page
names in its head.

Pure: bytes in, articles out; no network, no database (``services/feeds.py`` fetches and saves).

- The XML goes through expat with a tree of its own: a declaration of an entity (``<!ENTITY``) refuses the whole
  feed before and while parsing, and nothing outside the document is ever read (EC-2). Broken XML refuses it too.
- Elements are found by their local name, whatever namespace a feed uses, so the three formats share one reader.
- An article needs an address: none, or one that is no web address (``javascript:``, ``mailto:``), leaves it out;
  a relative one is resolved at the address of the feed (EC-4).
- Newest first: by the date when every article has one, else in the feed's own order.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree
from xml.parsers import expat

TITLE_MOST = 500
URL_MOST = 2048
#: The types of a feed in ``<link rel="alternate" type=…>`` (AC-7).
FEED_TYPES = ("application/rss+xml", "application/atom+xml")
_ENTITY = re.compile(rb"<!\s*ENTITY", re.IGNORECASE)


class NotFeed(Exception):
    """Not a feed nexmark reads: broken XML, an entity declared, or another kind of document."""


@dataclass
class Article:
    url: str
    title: str
    at: datetime | None = None


@dataclass
class Parsed:
    title: str
    articles: list[Article] = field(default_factory=list)


def _local(name: str) -> str:
    return name.rsplit("}", 1)[-1]


def _kids(element: Any, name: str) -> list[Any]:
    return [kid for kid in element if _local(kid.tag) == name]


def _kid(element: Any, name: str) -> Any:
    found = _kids(element, name)
    return found[0] if found else None


def _text(element: Any) -> str:
    if element is None:
        return ""
    return " ".join("".join(element.itertext()).split())


def _refuse_entity(*_args: Any) -> None:
    raise NotFeed("entity")


def _tree(body: bytes) -> Any:
    """The document as an element tree, read by expat without entities and without anything from outside."""
    if _ENTITY.search(body) or _ENTITY.search(body.replace(b"\x00", b"")):
        raise NotFeed("entity")
    builder = ElementTree.TreeBuilder()

    def name_of(raw: str) -> str:
        return "{" + raw.replace("\x01", "}", 1) if "\x01" in raw else raw

    parser = expat.ParserCreate(namespace_separator="\x01")
    parser.buffer_text = True
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    parser.EntityDeclHandler = _refuse_entity
    parser.ExternalEntityRefHandler = lambda *_args: 0
    parser.StartElementHandler = lambda name, attrs: builder.start(
        name_of(name), {name_of(key): value for key, value in attrs.items()})
    parser.EndElementHandler = lambda name: builder.end(name_of(name))
    parser.CharacterDataHandler = builder.data
    try:
        parser.Parse(body, True)
        return builder.close()
    except (expat.ExpatError, ValueError, AssertionError, RecursionError) as problem:
        raise NotFeed("broken") from problem


def _date(raw: str) -> datetime | None:
    text = raw.strip()
    if not text:
        return None
    try:
        found = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError):
        found = None
    if found is None:
        try:
            found = datetime.fromisoformat(text)
        except ValueError:
            return None
    return found if found.tzinfo is not None else found.replace(tzinfo=UTC)


def web_address(raw: str, base: str) -> str:
    """``raw`` resolved at ``base`` as a web address, or "" (EC-4)."""
    text = raw.strip()
    if not text:
        return ""
    try:
        url = urljoin(base, text)
        parts = urlsplit(url)
    except ValueError:
        return ""
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname or len(url) > URL_MOST:
        return ""
    if any(char.isspace() for char in url):
        return ""
    return url


def _atom_link(entry: Any) -> str:
    links = _kids(entry, "link")
    for link in links:
        if link.get("rel", "alternate") == "alternate" and link.get("href"):
            return link.get("href", "")
    return ""


def _rss_link(item: Any) -> str:
    link = _text(_kid(item, "link"))
    if link:
        return link
    guid = _kid(item, "guid")
    if guid is not None and guid.get("isPermaLink", "true").lower() != "false":
        return _text(guid)
    return ""


def parse(body: bytes, base: str) -> Parsed:
    """The feed's title and articles, newest first; ``NotFeed`` for anything else."""
    root = _tree(body)
    kind = _local(root.tag)
    articles: list[Article] = []
    if kind == "rss":
        channel = _kid(root, "channel")
        if channel is None:
            raise NotFeed("no_channel")
        title = _text(_kid(channel, "title"))
        for item in _kids(channel, "item"):
            url = web_address(_rss_link(item), base)
            if url:
                when = _text(_kid(item, "pubDate")) or _text(_kid(item, "date"))
                articles.append(Article(url, _text(_kid(item, "title"))[:TITLE_MOST], _date(when)))
    elif kind == "RDF":
        title = _text(_kid(_kid(root, "channel"), "title")) if _kid(root, "channel") is not None else ""
        for item in _kids(root, "item"):
            url = web_address(_text(_kid(item, "link")) or item.get(
                "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}about", ""), base)
            if url:
                articles.append(Article(url, _text(_kid(item, "title"))[:TITLE_MOST], _date(_text(_kid(item, "date")))))
    elif kind == "feed":
        title = _text(_kid(root, "title"))
        for entry in _kids(root, "entry"):
            url = web_address(_atom_link(entry), base)
            if url:
                when = _text(_kid(entry, "published")) or _text(_kid(entry, "updated"))
                articles.append(Article(url, _text(_kid(entry, "title"))[:TITLE_MOST], _date(when)))
    else:
        raise NotFeed("kind")
    if articles and all(article.at is not None for article in articles):
        articles.sort(key=lambda article: article.at or datetime.min.replace(tzinfo=UTC), reverse=True)
    return Parsed(title[:TITLE_MOST], articles)


def looks_like_html(content_type: str, body: bytes) -> bool:
    if "html" in content_type.lower() and "xml" not in content_type.lower():
        return True
    head = body[:512].lstrip().lower()
    return head.startswith((b"<!doctype html", b"<html"))


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found: list[dict[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "link":
            return
        values = {name.lower(): (value or "") for name, value in attrs}
        rels = values.get("rel", "").lower().split()
        kind = values.get("type", "").lower().split(";")[0].strip()
        if "alternate" in rels and kind in FEED_TYPES and values.get("href"):
            self.found.append({"href": values["href"], "title": values.get("title", ""), "type": kind})


def discover(body: bytes, base: str, charset: str | None = None) -> list[dict[str, str]]:
    """The feeds a page names in its head (``<link rel="alternate" type="application/rss+xml|atom+xml">``)."""
    try:
        text = body.decode(charset or "utf-8", errors="replace")
    except LookupError:
        text = body.decode("utf-8", errors="replace")
    reader = _Links()
    try:
        reader.feed(text[:2_000_000])
    except (AssertionError, ValueError):
        pass
    out = []
    seen: set[str] = set()
    for each in reader.found:
        url = web_address(each["href"], base)
        if url and url not in seen:
            seen.add(url)
            out.append({"url": url, "title": " ".join(each["title"].split())[:TITLE_MOST], "type": each["type"]})
    return out
