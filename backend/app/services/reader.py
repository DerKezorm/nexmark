"""The quiet reading view of a version (MARK-26), by rules and without AI.

A version's content becomes a list of **blocks**: ``{"k": kind, "x": text, "a": [[start, end, href], ...]}`` with the
kinds ``h2``, ``h3``, ``h4`` (headings), ``p``, ``li``, ``quote`` and ``pre``; ``a`` holds the links inside the text
(web addresses only, by their place in ``x``). Nothing in a block is HTML: the page draws text, so nothing of the page
can run (EC-6).

- **From the HTML copy** (MARK-24 ``page.html``, also an uploaded HTML file of MARK-27) when the version has one: the
  page's outline. The main content is found like Readability does: navigation, headers, footers, side bars, forms,
  media and blocks whose class or id smell of menus, comments, sharing or ads go first; then every paragraph with some
  text adds to the score of its parent and half of it to the grandparent, and the best scored element (with its
  siblings that score well) is the article. A ``main`` or ``article`` that holds nearly all of the text wins.
- **From the text** of the version otherwise (or when the outline holds hardly any text): one paragraph per line.

The blocks of a version are written once to ``reader.json`` in the version's folder and read from there afterwards,
so the places of the highlights (``services/highlights``) never move, also when the HTML copy goes by the age limits.
"""

from __future__ import annotations

import json
import logging
import re
from html.parser import HTMLParser
from typing import Any

from ..models_archive import Version
from . import archive

logger = logging.getLogger("nexmark.reader")

READER_FILE = "reader.json"
#: Below this much text the outline of the HTML copy is not trusted and the version's text is read instead.
OUTLINE_LEAST = 200
#: The most characters the view holds (a version keeps at most as much text, ``TEXT_MOST``).
TEXT_MOST = 500_000

_DROP = {"script", "style", "noscript", "template", "svg", "iframe", "object", "embed", "canvas", "math", "nav",
         "header", "footer", "aside", "form", "button", "select", "input", "textarea", "dialog", "menu", "figure",
         "img", "picture", "video", "audio", "source", "head", "title", "meta", "link", "label", "fieldset"}
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
_BLOCKS = {"address", "article", "aside", "blockquote", "body", "dd", "details", "div", "dl", "dt", "figcaption",
           "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "ol", "p", "pre", "section", "summary",
           "table", "tbody", "td", "th", "thead", "tfoot", "tr", "ul", "caption", "html"}
_ROLES_OUT = {"navigation", "banner", "contentinfo", "complementary", "search", "menu", "menubar", "dialog",
              "alertdialog", "toolbar"}
_NEGATIVE = re.compile(
    r"(^|[-_\s])(nav|navbar|menu|footer|header|masthead|sidebar|side-bar|widget|comment|comments|share|sharing|social|"
    r"related|promo|advert|ads?|sponsor|banner|cookie|consent|newsletter|subscribe|breadcrumbs?|pagination|popup|"
    r"modal|toolbar|tags|author-box|byline-share|skip)([-_\s]|$)", re.IGNORECASE)
_POSITIVE = re.compile(r"(article|body|content|entry|main|page|post|text|blog|story|prose)", re.IGNORECASE)
_SPACE = re.compile(r"\s+")
_HEADING = {"h1": "h2", "h2": "h2", "h3": "h3", "h4": "h4", "h5": "h4", "h6": "h4"}


class _Node:
    __slots__ = ("attrs", "kids", "parent", "tag")

    def __init__(self, tag: str, attrs: dict[str, str], parent: _Node | None) -> None:
        self.tag = tag
        self.attrs = attrs
        self.kids: list[_Node | str] = []
        self.parent = parent


class _Tree(HTMLParser):
    """A light tree of the HTML copy; implied ends (``p``, ``li``) close where a browser would close them."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("root", {}, None)
        self.at = self.root

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("p", "li", "dt", "dd") or tag in _BLOCKS and self.at.tag == "p":
            self._close_open(tag)
        node = _Node(tag, {name: value or "" for name, value in attrs}, self.at)
        self.at.kids.append(node)
        if tag not in _VOID:
            self.at = node

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.at.kids.append(_Node(tag, {name: value or "" for name, value in attrs}, self.at))

    def _close_open(self, tag: str) -> None:
        closes = {"p": {"p"}, "li": {"li"}, "dt": {"dt", "dd"}, "dd": {"dt", "dd"}}.get(tag, {"p"})
        node: _Node | None = self.at
        while node is not None and node.tag not in ("root", "body", "ul", "ol", "dl", "div", "section", "article",
                                                     "main", "blockquote", "td"):
            if node.tag in closes:
                self.at = node.parent or self.root
                return
            node = node.parent

    def handle_endtag(self, tag: str) -> None:
        node: _Node | None = self.at
        while node is not None and node.tag != "root":
            if node.tag == tag:
                self.at = node.parent or self.root
                return
            node = node.parent

    def handle_data(self, data: str) -> None:
        if data:
            self.at.kids.append(data)


def _out(node: _Node) -> bool:
    if node.tag in _DROP:
        return True
    attrs = node.attrs
    if "hidden" in attrs or attrs.get("aria-hidden", "").lower() == "true" or attrs.get("role", "") in _ROLES_OUT:
        return True
    style = attrs.get("style", "").replace(" ", "").lower()
    if "display:none" in style or "visibility:hidden" in style:
        return True
    if node.tag in ("html", "body", "main", "article"):
        return False
    smell = f"{attrs.get('class', '')} {attrs.get('id', '')}"
    return bool(_NEGATIVE.search(smell)) and not _POSITIVE.search(smell)


def _prune(node: _Node) -> None:
    node.kids = [kid for kid in node.kids if isinstance(kid, str) or not _out(kid)]
    for kid in node.kids:
        if isinstance(kid, _Node):
            _prune(kid)


def _text(node: _Node | str) -> str:
    if isinstance(node, str):
        return node
    return "".join(_text(kid) for kid in node.kids)


def _walk(node: _Node) -> list[_Node]:
    out = [node]
    for kid in node.kids:
        if isinstance(kid, _Node):
            out.extend(_walk(kid))
    return out


def _main(root: _Node) -> _Node:
    """The element that holds the article (Readability's idea, simplified)."""
    nodes = _walk(root)
    whole = len(_SPACE.sub(" ", _text(root)).strip()) or 1
    for tag in ("article", "main"):
        found = [node for node in nodes if node.tag == tag]
        if len(found) == 1 and len(_SPACE.sub(" ", _text(found[0])).strip()) >= 0.6 * whole:
            return found[0]
    scores: dict[int, float] = {}
    by_id: dict[int, _Node] = {}
    for node in nodes:
        if node.tag not in ("p", "pre", "td", "blockquote", "li", "dd"):
            continue
        words = _SPACE.sub(" ", _text(node)).strip()
        if len(words) < 25:
            continue
        score = 1 + words.count(",") + words.count("،") + min(len(words) / 100, 3)
        parent = node.parent
        if parent is not None:
            scores[id(parent)] = scores.get(id(parent), 0) + score
            by_id[id(parent)] = parent
            grand = parent.parent
            if grand is not None:
                scores[id(grand)] = scores.get(id(grand), 0) + score / 2
                by_id[id(grand)] = grand
    if not scores:
        return root
    best = by_id[max(scores, key=lambda key: scores[key])]
    # Siblings that score well belong to the article too (an article split into several divs).
    parent = best.parent
    if parent is not None and best.tag not in ("body", "html", "root"):
        good = [kid for kid in parent.kids if isinstance(kid, _Node) and kid is not best
                and scores.get(id(kid), 0) >= 0.25 * scores[id(best)]]
        if good:
            return parent
    return best


class _Writer:
    def __init__(self) -> None:
        self.blocks: list[dict[str, Any]] = []
        self.size = 0
        self._text: list[str] = []
        #: The length of ``_text``, kept as it grows: counting it again at every link made a block with many links
        #: slow (MARK-26 EC-10).
        self._count = 0
        self._links: list[list[Any]] = []
        self._kind = "p"
        self._link: tuple[int, str] | None = None

    def _length(self) -> int:
        return self._count

    def flush(self) -> None:
        raw = "".join(self._text)
        if self._kind == "pre":
            text = raw.strip("\n")
            shift = len(raw) - len(raw.lstrip("\n"))
            links = [[start - shift, end - shift, href] for start, end, href in self._links]
        else:
            text, links = _collapse(raw, self._links)
        self._text, self._links, self._link, self._count = [], [], None, 0
        if not text.strip() or self.size >= TEXT_MOST:
            return
        text = text[: TEXT_MOST - self.size]
        self.size += len(text)
        block: dict[str, Any] = {"k": self._kind, "x": text}
        kept = [[max(0, start), min(len(text), end), href] for start, end, href in links if start < len(text) and
                end > start]
        if kept:
            block["a"] = kept
        self.blocks.append(block)

    def start(self, kind: str) -> None:
        self.flush()
        self._kind = kind

    def add(self, data: str) -> None:
        self._text.append(data)
        self._count += len(data)

    def link_start(self, href: str) -> None:
        self._link = (self._length(), href)

    def link_end(self) -> None:
        if self._link is not None:
            start, href = self._link
            if self._length() > start:
                self._links.append([start, self._length(), href])
            self._link = None


def _collapse(raw: str, links: list[list[Any]]) -> tuple[str, list[list[Any]]]:
    """Blanks collapse to one and the ends go; link places move along."""
    out: list[str] = []
    places: list[int] = []
    space = True
    for char in raw:
        places.append(len(out))
        if char.isspace():
            if not space:
                out.append(" ")
            space = True
        else:
            out.append(char)
            space = False
    places.append(len(out))
    text = "".join(out)
    lead = len(text) - len(text.lstrip(" "))
    text = text.strip(" ")

    def moved(at: int) -> int:
        return max(0, min(len(text), places[min(at, len(places) - 1)] - lead))

    return text, [[moved(start), moved(end), href] for start, end, href in links if moved(end) > moved(start)]


def _web(href: str) -> str:
    href = href.strip()
    return href if re.match(r"^https?://", href, re.IGNORECASE) and len(href) <= 2048 else ""


def _emit(node: _Node | str, out: _Writer, kind: str) -> None:
    if isinstance(node, str):
        out.add(node)
        return
    tag = node.tag
    if tag in _HEADING:
        out.start(_HEADING[tag])
        for kid in node.kids:
            _emit(kid, out, _HEADING[tag])
        out.start(kind)
        return
    if tag == "pre":
        out.start("pre")
        out.add(_text(node))
        out.start(kind)
        return
    if tag == "blockquote":
        out.start("quote")
        for kid in node.kids:
            _emit(kid, out, "quote")
        out.start(kind)
        return
    if tag in ("li", "dt", "dd"):
        out.start("li" if kind != "quote" else "quote")
        for kid in node.kids:
            _emit(kid, out, "li" if kind != "quote" else "quote")
        out.start(kind)
        return
    if tag == "br":
        out.add("\n")
        return
    if tag in _BLOCKS:
        out.start(kind)
        for kid in node.kids:
            _emit(kid, out, kind)
        out.start(kind)
        return
    if tag == "a":
        href = _web(node.attrs.get("href", ""))
        if href:
            out.link_start(href)
        for kid in node.kids:
            _emit(kid, out, kind)
        if href:
            out.link_end()
        return
    for kid in node.kids:
        _emit(kid, out, kind)


def from_html(html: str, title: str = "") -> list[dict[str, Any]]:
    tree = _Tree()
    try:
        tree.feed(html)
        tree.close()
    except (AssertionError, ValueError):  # pragma: no cover - HTMLParser hardly raises
        return []
    _prune(tree.root)
    main = _main(tree.root)
    writer = _Writer()
    _emit(main, writer, "p")
    writer.flush()
    blocks = writer.blocks
    # The page's own title as the first heading would stand twice under the view's title.
    if blocks and blocks[0]["k"] in ("h2", "h3") and _SPACE.sub(" ", blocks[0]["x"]).strip().casefold() == \
            _SPACE.sub(" ", title).strip().casefold():
        blocks = blocks[1:]
    return blocks


def from_text(text: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    size = 0
    for line in text.splitlines():
        line = _SPACE.sub(" ", line).strip()
        if not line or size >= TEXT_MOST:
            continue
        line = line[: TEXT_MOST - size]
        size += len(line)
        out.append({"k": "p", "x": line})
    return out


def _size(blocks: list[dict[str, Any]]) -> int:
    return sum(len(block["x"]) for block in blocks)


#: How much there is to read in the blocks (MARK-34: ``click``).
blocks_size = _size


def _make(version: Version) -> tuple[list[dict[str, Any]], str]:
    folder = archive.version_dir(version)
    page = folder / archive.HTML_FILE
    if version.html_bytes and not version.shot_dropped and page.is_file():
        try:
            blocks = from_html(page.read_text(encoding="utf-8", errors="replace"), version.title)
        except (OSError, RecursionError):
            blocks = []
        if _size(blocks) >= OUTLINE_LEAST or (blocks and len(version.text or "") < OUTLINE_LEAST):
            return blocks, "html"
    return from_text(version.text or ""), "text"


def blocks_of(version: Version, *, keep: bool = True) -> tuple[list[dict[str, Any]], str]:
    """The blocks of a version and where they came from (``html``, ``text``), from ``reader.json`` when there is one.
    ``keep``: write them there for the next time (a version's content never changes)."""
    path = archive.version_dir(version) / READER_FILE
    if path.is_file():
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(stored, dict) and isinstance(stored.get("blocks"), list):
                return stored["blocks"], str(stored.get("source") or "text")
        except (OSError, ValueError):
            pass
    blocks, source = _make(version)
    if keep and blocks and path.parent.is_dir():
        try:
            temporary = path.with_suffix(".part")
            temporary.write_text(json.dumps({"source": source, "blocks": blocks}, ensure_ascii=False),
                                 encoding="utf-8")
            temporary.replace(path)
        except OSError:
            logger.warning("Reading view not kept version=%s", version.id)
    return blocks, source


def flat(blocks: list[dict[str, Any]]) -> list[int]:
    """Where each block starts in the text of all blocks, one place between two blocks (the global places of the
    highlights)."""
    starts: list[int] = []
    at = 0
    for block in blocks:
        starts.append(at)
        at += len(block["x"]) + 1
    return starts
