"""The page as one HTML file (MARK-24 AC-2, AC-4, EC-1, EC-5): what the browser showed, with its pictures, styles and
fonts inside, without anything that runs or loads.

In the browser ``SNAPSHOT`` copies the document as it stands after loading and scrolling: every picture gets the
address it really shows (``currentSrc``), a canvas that may be read becomes a picture, and scripts, frames, media,
``<link>``, ``<style>`` and ``<base>`` leave the copy. The style sheets come beside it in their order, as the browser
read them (``cssRules``) or, where it may not read them (another website's), as an address.

Here ``build`` makes the file: the HTML goes through a strict rewriter (``_Rewriter``) that keeps only what cannot
run or load, so even a copy that slipped past the browser stays harmless: no element that runs or embeds, no ``on…``
attribute, no ``javascript:`` or other foreign address, no form target, no ``<meta http-equiv>``. Every address of a
picture, a font or a style sheet is replaced by the bytes the browser already fetched through the gate (``resources``,
EC-1: what the gate refused is not among them); what is not there is missing visibly (an empty picture with its
``alt``) instead of loading when the file is opened. Links to other pages stay links. The file carries its own
``Content-Security-Policy`` (nothing from outside, no script) for when it is opened from a disk; nexmark serves it
with the same rule and ``sandbox`` (``routers/archive.py``, AC-4).
"""

from __future__ import annotations

import base64
import html
import re
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit

#: The biggest file kept (EC-2); a bigger one is "too large".
HTML_MOST = 25 * 1024 * 1024
#: One resource and all of them together that are put inside.
RESOURCE_MOST = 8 * 1024 * 1024
RESOURCES_MOST = 40 * 1024 * 1024
#: How deep ``@import`` is followed.
IMPORT_DEPTH = 3

POLICY = "default-src 'none'; img-src data:; style-src 'unsafe-inline'; font-src data:; form-action 'none'"

SNAPSHOT = r"""
() => {
  const abs = (value) => { try { return new URL(value, document.baseURI).href } catch (e) { return '' } };
  const sheets = [];
  for (const node of document.querySelectorAll('link[rel~="stylesheet" i], style')) {
    if (node.tagName === 'LINK' && node.disabled) continue;
    let text = null;
    try { if (node.sheet) text = Array.from(node.sheet.cssRules).map((rule) => rule.cssText).join('\n') }
    catch (e) { text = null }
    const href = node.tagName === 'LINK' ? abs(node.getAttribute('href') || '') : '';
    sheets.push({ href, text, base: href || document.baseURI, media: node.getAttribute('media') || '' });
  }
  const live = Array.from(document.querySelectorAll('img'));
  const canvases = Array.from(document.querySelectorAll('canvas'));
  const copy = document.documentElement.cloneNode(true);
  Array.from(copy.querySelectorAll('img')).forEach((img, index) => {
    const shown = live[index] ? (live[index].currentSrc || abs(live[index].getAttribute('src') || '')) : '';
    if (shown) img.setAttribute('src', shown); else img.removeAttribute('src');
    for (const name of ['srcset', 'sizes', 'loading', 'decoding']) img.removeAttribute(name);
  });
  Array.from(copy.querySelectorAll('canvas')).forEach((canvas, index) => {
    let data = '';
    try { data = canvases[index] ? canvases[index].toDataURL('image/png') : '' } catch (e) { data = '' }
    if (!data || data.length < 32) return;
    const img = document.createElement('img');
    img.setAttribute('src', data);
    img.setAttribute('width', canvas.getAttribute('width') || String(canvases[index].width));
    img.setAttribute('height', canvas.getAttribute('height') || String(canvases[index].height));
    if (canvas.getAttribute('style')) img.setAttribute('style', canvas.getAttribute('style'));
    if (canvas.getAttribute('class')) img.setAttribute('class', canvas.getAttribute('class'));
    canvas.replaceWith(img);
  });
  const gone = 'script,noscript,template,iframe,frame,frameset,object,embed,video,audio,source,track,link,style,'
    + 'base,meta,portal,xmp,noembed,noframes,plaintext,applet';
  for (const node of copy.querySelectorAll(gone)) node.remove();
  for (const node of copy.querySelectorAll('[href],[src]')) {
    for (const name of ['href', 'src']) {
      const value = node.getAttribute(name);
      if (value && !/^\s*(data:|#)/i.test(value)) node.setAttribute(name, abs(value));
    }
  }
  return { html: copy.outerHTML, sheets, base: document.baseURI };
}
"""

#: Elements that leave the file with all they hold.
_DROP = frozenset({
    "script", "noscript", "template", "iframe", "frame", "frameset", "object", "embed", "video", "audio", "source",
    "track", "link", "style", "base", "meta", "portal", "xmp", "noembed", "noframes", "plaintext", "applet", "param",
    "set", "animate", "animatemotion", "animatetransform", "handler", "listener", "title",
})
_VOID = frozenset({"area", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track",
                   "wbr", "base"})
#: Attributes that may load, send or run, whatever their value.
_ATTR_DROP = frozenset({
    "srcset", "sizes", "ping", "action", "formaction", "integrity", "nonce", "poster", "data", "codebase",
    "lowsrc", "dynsrc", "longdesc", "background", "manifest", "target", "http-equiv", "autofocus", "srcdoc",
    "attributename", "from", "to", "values", "by", "begin", "xml:base", "is",
})
_LINK_SCHEMES = ("http", "https", "mailto", "tel")
_URL = re.compile(r"""url\(\s*(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)'|([^)\s]*))\s*\)""", re.IGNORECASE)
_IMPORT = re.compile(r"""@import\s+(?:url\(\s*)?["']?([^"')\s;]+)["']?\s*\)?\s*([^;]*);""", re.IGNORECASE)
_ESCAPE = re.compile(r"\\([0-9a-fA-F]{1,6})\s?")
_OUTSIDE = re.compile(r"""(["'])\s*(?:(?:https?|ftp|wss?):|//)[^"']*\1""", re.IGNORECASE)


def _unescape(match: re.Match[str]) -> str:
    code = int(match.group(1), 16)
    return chr(code) if 0 < code <= 0x10FFFF and not 0xD800 <= code <= 0xDFFF else "\uFFFD"


_EXPRESSION = re.compile(r"expression\s*\(|-moz-binding|behavior\s*:", re.IGNORECASE)
_CONTENT_TYPE = re.compile(r"^[a-z0-9][a-z0-9.+-]*/[a-z0-9][a-z0-9.+-]*$")


class Resources:
    """What the browser fetched for the page (address → type and bytes), within ``RESOURCES_MOST``."""

    def __init__(self) -> None:
        self.found: dict[str, tuple[str, bytes]] = {}
        self.size = 0

    def add(self, url: str, content_type: str, body: bytes) -> None:
        if not body or len(body) > RESOURCE_MOST or self.size + len(body) > RESOURCES_MOST or url in self.found:
            return
        kind = content_type.split(";", 1)[0].strip().lower()
        self.found[url] = (kind if _CONTENT_TYPE.match(kind) else "application/octet-stream", body)
        self.size += len(body)

    def data_url(self, url: str) -> str | None:
        found = self.found.get(url.split("#", 1)[0])
        if found is None:
            return None
        kind, body = found
        if kind in ("text/html", "application/xhtml+xml", "application/javascript", "text/javascript"):
            return None
        return f"data:{kind};base64,{base64.b64encode(body).decode('ascii')}"

    def text(self, url: str) -> str | None:
        found = self.found.get(url.split("#", 1)[0])
        return found[1].decode("utf-8", errors="replace") if found else None


def _safe_data(value: str) -> bool:
    """A ``data:`` address that only shows: a picture or a font, never HTML or a script."""
    head = value[5:60].strip().lower()
    return head.startswith(("image/", "font/", "application/font", "application/x-font", "application/vnd.ms-font"))


def _inline_url(value: str, base: str, resources: Resources) -> str:
    """An address inside CSS or a picture's ``src``: the bytes as ``data:``, or empty when they are not there."""
    value = value.strip()
    if value.lower().startswith("data:"):
        return value if _safe_data(value) else ""
    if value.startswith("#"):
        return value
    try:
        address = urljoin(base, value)
    except ValueError:
        return ""
    return resources.data_url(address) or ""


def css(text: str, base: str, resources: Resources, depth: int = 0) -> str:
    """A style sheet with its ``@import``s inside and every ``url()`` as ``data:`` (or nothing)."""

    def imported(match: re.Match[str]) -> str:
        if depth >= IMPORT_DEPTH:
            return ""
        try:
            address = urljoin(base, match.group(1))
        except ValueError:
            return ""
        inner = resources.text(address)
        if inner is None:
            return ""
        body = css(inner, address, resources, depth + 1)
        media = match.group(2).strip()
        return f"@media {media} {{\n{body}\n}}" if media and media.lower() != "all" else body

    # CSS escapes ("\\75 rl(") are read as what they stand for, so no address hides behind them (AC-2).
    text = _ESCAPE.sub(_unescape, text)
    text = _IMPORT.sub(imported, text)

    def url(match: re.Match[str]) -> str:
        raw = next((group for group in match.groups() if group is not None), "")
        found = _inline_url(raw.replace("\\", ""), base, resources)
        return f'url("{found}")' if found else 'url("data:,")'

    text = _URL.sub(url, text)
    # An address outside url(), as in image-set("https://…" 1x), stays empty: the copy names nothing outside it.
    text = _OUTSIDE.sub('""', text)
    text = _EXPRESSION.sub("/* - */", text)
    # Never close the <style> it stands in.
    return re.sub(r"</(style)", r"<\\/\1", text, flags=re.IGNORECASE)


class _Rewriter(HTMLParser):
    def __init__(self, base: str, resources: Resources) -> None:
        super().__init__(convert_charrefs=True)
        self.base = base
        self.resources = resources
        self.out: list[str] = []
        self.skip: list[str] = []
        self.head_seen = False

    def _attrs(self, tag: str, attrs: list[tuple[str, str | None]]) -> str:
        kept: list[str] = []
        for name, value in attrs:
            name = name.lower()
            if not re.fullmatch(r"[a-z_:][a-z0-9_.:-]*", name) or name.startswith("on") or name in _ATTR_DROP:
                continue
            value = value or ""
            if name in ("href", "xlink:href"):
                if tag in ("a", "area"):
                    value = self._link(value)
                else:
                    value = value if value.startswith("#") else _inline_url(value, self.base, self.resources)
                if not value:
                    continue
            elif name == "src":
                value = _inline_url(value, self.base, self.resources) if tag == "img" else ""
                if not value:
                    continue
            elif name == "style":
                value = css(value, self.base, self.resources)
            elif name in ("type",) and tag in ("button", "input") and value.lower() in ("submit", "image"):
                value = "button"
            kept.append(f' {name}="{html.escape(value, quote=True)}"')
        return "".join(kept)

    def _link(self, value: str) -> str:
        value = value.strip()
        if value.startswith("#"):
            return value
        try:
            address = urljoin(self.base, value)
            scheme = urlsplit(address).scheme.lower()
        except ValueError:
            return ""
        return address if scheme in _LINK_SCHEMES else ""

    def _start(self, tag: str, attrs: list[tuple[str, str | None]], closed: bool) -> None:
        tag = tag.lower()
        if self.skip:
            if tag not in _VOID and not closed:
                self.skip.append(tag)
            return
        if tag in _DROP:
            if tag not in _VOID and not closed:
                self.skip.append(tag)
            return
        if not re.fullmatch(r"[a-z][a-z0-9-]*", tag):
            return
        self.out.append(f"<{tag}{self._attrs(tag, attrs)}>")
        if tag == "head":
            self.head_seen = True
            self.out.append("<!--nexmark-head-->")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._start(tag, attrs, False)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._start(tag, attrs, True)
        tag = tag.lower()
        if not self.skip and tag not in _DROP and tag not in _VOID and re.fullmatch(r"[a-z][a-z0-9-]*", tag):
            self.out.append(f"</{tag}>")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self.skip:
            if tag in self.skip:
                while self.skip and self.skip.pop() != tag:
                    pass
            return
        if tag in _DROP or tag in _VOID or not re.fullmatch(r"[a-z][a-z0-9-]*", tag):
            return
        self.out.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if not self.skip:
            self.out.append(html.escape(data, quote=False))


class BlankFields(_Rewriter):
    """The rewriter for a page from the account's own browser (MARK-32 EC-2): besides everything ``_Rewriter`` drops,
    no input or button keeps its value, no box its tick, no choice its selection, no text area and nothing editable
    (``contenteditable``: a mail being written, a chat's input) its text, also hidden ones and passwords, even if the
    browser let one slip through. ``<textarea/>`` counts as open, as browsers read it (review B8)."""

    _FIELDS = frozenset({"input", "select", "option", "textarea", "button"})
    _VALUES = frozenset({"value", "checked", "selected"})

    def __init__(self, base: str, resources: Resources) -> None:
        super().__init__(base, resources)
        self.in_text_area = 0
        #: Elements open inside an editable one, itself counted; 0 outside.
        self.in_editable = 0

    def _attrs(self, tag: str, attrs: list[tuple[str, str | None]]) -> str:
        if tag in self._FIELDS:
            attrs = [(name, value) for name, value in attrs
                     if name.lower() not in self._VALUES or (tag == "option" and name.lower() == "value")]
        return super()._attrs(tag, attrs)

    def _start(self, tag: str, attrs: list[tuple[str, str | None]], closed: bool) -> None:
        super()._start(tag, attrs, closed)
        tag = tag.lower()
        if self.skip or tag in _VOID or closed:
            return
        if self.in_editable:
            self.in_editable += 1
        elif any(name.lower() == "contenteditable" and (value or "").strip().lower() != "false"
                 for name, value in attrs):
            self.in_editable = 1
        if tag == "textarea":
            self.in_text_area += 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "textarea":
            self.handle_starttag(tag, attrs)
            return
        super().handle_startendtag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "textarea" and self.in_text_area:
            self.in_text_area -= 1
        if self.in_editable and not self.skip and tag.lower() not in _VOID:
            self.in_editable -= 1
        super().handle_endtag(tag)

    def handle_data(self, data: str) -> None:
        if not self.in_text_area and not self.in_editable:
            super().handle_data(data)


def build(snapshot: dict[str, Any], resources: Resources, title: str = "",
          rewriter: type[_Rewriter] = _Rewriter) -> bytes:
    """The one HTML file from ``SNAPSHOT``'s answer and the fetched resources (``rewriter``: ``BlankFields`` for a
    page from the account's browser)."""
    base = str(snapshot.get("base") or "")
    styles: list[str] = []
    for sheet in snapshot.get("sheets") or []:
        if not isinstance(sheet, dict):
            continue
        text = sheet.get("text")
        sheet_base = str(sheet.get("base") or base)
        if not isinstance(text, str):
            text = resources.text(str(sheet.get("href") or "")) if sheet.get("href") else None
        if not text:
            continue
        body = css(text, sheet_base, resources)
        media = str(sheet.get("media") or "").strip()
        if media and media.lower() != "all" and "<" not in media and "{" not in media:
            body = f"@media {media} {{\n{body}\n}}"
        styles.append(f"<style>\n{body}\n</style>")
    rewriting = rewriter(base, resources)
    rewriting.feed(str(snapshot.get("html") or ""))
    rewriting.close()
    page = "".join(rewriting.out)
    head = (f'<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="{POLICY}">'
            f"<title>{html.escape(title, quote=False)}</title>{''.join(styles)}")
    if "<!--nexmark-head-->" in page:
        page = page.replace("<!--nexmark-head-->", head, 1)
    else:
        page = f"<head>{head}</head>{page}"
    return ("<!DOCTYPE html>\n" + page).encode("utf-8")
