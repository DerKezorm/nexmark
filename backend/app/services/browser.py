"""The invisible browser (MARK-4): Chromium through Playwright for pages whose content JavaScript makes (AC-2, AC-3)
and for every screenshot (AC-1, AC-11).

**One browser process**, kept in a thread of its own (Playwright's sync API belongs to the thread that started it):
the pages come one after the other through a queue, so the memory stays that of one page. It starts with the first
page, ends after ``IDLE_SECONDS`` without work and starts anew after ``PAGES_PER_RUN`` pages (a long-running Chromium
grows).

**The wall** (D8, EC-4, MARK-18 EC-3): every connection of the browser, the page itself, its redirects, pictures and
scripts, goes through a gate of its own (``browser_gate``, a proxy per visit) that asks ``netguard`` and connects to
exactly the address checked there; Chromium never resolves a name itself. One into the home network is refused unless
the operator allowed it; a page whose own address was refused answers ``local``. WebSockets get no server, WebRTC no
way past the gate, service workers and downloads are off.

**Hanging** (EC-11): a visit has ``VISIT_SECONDS``; a page that keeps the browser busy past that (a script looping
forever) ends the whole browser (``_kill_marked``), and the next page starts a new one.

**The screenshot** is the whole page ``SHOT_WIDTH`` wide, after scrolling to its end so late pictures come (AC-11),
as a JPEG; a page longer than ``SHOT_MOST`` is cut there (EC-3). Fixed and sticky parts stand once, where they are at
the top of the page (EC-13, ``PIN_FIXED``), and the way back up is instant even on a page that scrolls smoothly.
Cookie questions of the common consent tools and fixed layers that talk about cookies are hidden first, nothing is
clicked (AC-9); one that stays is in the picture (EC-2). With it come the blocks of the page (where they lie, their
text, a CSS selector) for choosing an area by a click (MARK-5 AC-8), the text of each area asked for and what the page
says of its price beside its text (``FACTS``, MARK-5 AC-19, EC-13).

**The copies** (MARK-24): when the visit asks for them (``Visit.copies``), the page also becomes a PDF (A4, with its
backgrounds, laid out as wide as the screenshot, ``PDF_SCALE``) and one HTML file (``page_copy``): the pictures, fonts
and style sheets for it are the answers the page got through the gate (EC-1: nothing the wall refused). Each is kept
up to ``COPY_MOST``; a bigger one or one that fails is missing with its reason (``too_large``, ``failed``, EC-2,
EC-3), and the visit goes on.

Without Playwright or Chromium nexmark runs on (MARK-1 EC-2): ``render`` answers ``browser_missing`` (or
``browser_failed`` when it does not start; ``browser_off`` when the operator switched it off, MARK-18), and ``state``
says ``none``/``stopped`` for the numbers of MARK-18. Tests replace ``ENGINE``.
"""

from __future__ import annotations

import io
import logging
import os
import queue
import secrets
import signal
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from ..models_archive import SHOT_MOST, SHOT_WIDTH
from . import browser_gate, page_copy, page_text

logger = logging.getLogger("nexmark.browser")

IDLE_SECONDS = 600
PAGES_PER_RUN = 200
#: How long a page may take to load, and the whole visit (past it the browser is ended, EC-11).
LOAD_MS = 30_000
VISIT_SECONDS = 90
#: How long a thread may take to get free after its browser was ended.
FREE_SECONDS = 15
#: Chromium's own WebRTC must not reach past the gate (it takes no proxy for UDP).
LAUNCH_ARGS = ("--disable-dev-shm-usage", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp")
#: The browser's proxy when a context names none: a closed port, so nothing ever goes out directly.
CLOSED_PROXY = "http://127.0.0.1:9"
VIEW_HEIGHT = 900
JPEG_QUALITY = 80
#: The most blocks ``boxes`` keeps of a page, and of each block's text (enough for a price with its words, so a newly
#: chosen area can be read on the version at once, MARK-5 AC-20).
BOXES_MOST = 1500
BOX_TEXT_MOST = 160
#: The most texts struck through that are read of a page.
STRUCK_MOST = 200
#: The greatest PDF or HTML file of a version (MARK-24 EC-2).
COPY_MOST = 25 * 1024 * 1024
#: A4 is 210 mm, 793.7 CSS pixels; the page is laid out ``SHOT_WIDTH`` wide and shrunk onto it.
PDF_SCALE = round(793.7 / SHOT_WIDTH, 3)
PDF = "pdf"
HTML = "html"
#: What the copies collect of the page's own answers.
_KEPT_TYPES = ("image", "font", "stylesheet")


@dataclass
class Rendered:
    error: str = ""
    final_url: str = ""
    status: int | None = None
    text: str = ""
    title: str = ""
    shot: bytes | None = None
    shot_cut: bool = False
    shot_size: tuple[int, int] = (0, 0)
    boxes: list[Any] | None = None
    areas: dict[str, str | None] = field(default_factory=dict)
    marks: dict[str, list[float]] = field(default_factory=dict)
    #: What ``FACTS`` read of the page (``prices.facts_of_parts`` makes them facts).
    facts: dict[str, Any] | None = None
    #: MARK-24: the page as a PDF and as one HTML file, or why one is missing (``too_large``, ``failed``).
    pdf: bytes | None = None
    html: bytes | None = None
    pdf_missing: str = ""
    html_missing: str = ""


@dataclass
class Visit:
    url: str
    allow_home: bool
    areas: tuple[str, ...] = ()
    #: The copies the version wants: ``pdf``, ``html`` (MARK-24).
    copies: tuple[str, ...] = ()


#: Hides the cookie questions of common consent tools and fixed layers about cookies; gives scrolling back.
HIDE_CONSENT = r"""
() => {
  const marks = new RegExp('(cookie|consent|gdpr|onetrust|didomi|usercentrics|cookiebot|qc-cmp|truste|trustarc|'
    + 'borlabs|klaro|sp_message|cky-|cmplz|cc-window|cc_banner|cmpbox|cmpwrapper|uc-banner|tarteaucitron|iubenda|'
    + 'privacy-?banner|eu-?cookie|osano|termly)', 'i');
  const words = /(cookie|consent|einwillig|datenschutz|privacy|tracking)/i;
  let hidden = 0;
  const hide = (el) => { el.style.setProperty('display', 'none', 'important'); hidden++; };
  for (const el of document.querySelectorAll('body *')) {
    if (!(el instanceof HTMLElement)) continue;
    const name = (el.id || '') + ' ' + (typeof el.className === 'string' ? el.className : '');
    const style = getComputedStyle(el);
    const fixed = style.position === 'fixed' || style.position === 'sticky';
    const modal = el.getAttribute('role') === 'dialog' || el.getAttribute('aria-modal') === 'true';
    if (marks.test(name) && (fixed || modal || el.parentElement === document.body)) { hide(el); continue; }
    if (fixed && el.offsetWidth > window.innerWidth * 0.3 && words.test((el.innerText || '').slice(0, 2000))) hide(el);
  }
  const known = '#usercentrics-root, #CybotCookiebotDialog, #onetrust-consent-sdk, #didomi-host, '
    + '.qc-cmp2-container, #sp_message_container, #cmpbox, #cmpbox2';
  for (const el of document.querySelectorAll(known)) hide(el);
  for (const el of [document.documentElement, document.body]) {
    if (!el) continue;
    if (getComputedStyle(el).overflow === 'hidden') el.style.setProperty('overflow', 'visible', 'important');
    if (getComputedStyle(el).position === 'fixed') el.style.setProperty('position', 'static', 'important');
  }
  return hidden;
}
"""

SCROLL = r"""
async (most) => {
  const wait = (ms) => new Promise((done) => setTimeout(done, ms));
  // A page that scrolls smoothly would still be on its way back up when the screenshot is taken (MARK-4 EC-13).
  for (const el of [document.documentElement, document.body]) {
    if (el) el.style.setProperty('scroll-behavior', 'auto', 'important');
  }
  const to = (y) => window.scrollTo({ top: y, left: 0, behavior: 'instant' });
  let y = 0;
  for (let step = 0; step < 40; step++) {
    const height = Math.min(document.documentElement.scrollHeight, most);
    if (y >= height) break;
    y += window.innerHeight;
    to(y);
    await wait(120);
  }
  to(0);
  for (let step = 0; step < 20 && (window.scrollY !== 0 || window.scrollX !== 0); step++) {
    await wait(50);
    to(0);
  }
  await wait(200);
  return document.documentElement.scrollHeight;
}
"""

#: Fixed and sticky parts (a header, a bar) once, where they stand at the top of the page, not in the middle of the
#: whole-page screenshot (MARK-4 EC-13): a sticky one goes back into its place in the page, a fixed one in the first
#: screen stays there as part of the page, one outside the first screen is hidden.
PIN_FIXED = r"""
(view) => {
  let pinned = 0;
  let hidden = 0;
  const set = (el, name, value) => el.style.setProperty(name, value, 'important');
  const found = [];
  for (const el of document.querySelectorAll('body *')) {
    if (!(el instanceof HTMLElement)) continue;
    const style = getComputedStyle(el);
    if (style.display === 'none') continue;
    if (style.position === 'sticky' || style.position === '-webkit-sticky') found.push([el, 'sticky']);
    else if (style.position === 'fixed') found.push([el, 'fixed', el.getBoundingClientRect()]);
  }
  for (const [el, kind, rect] of found) {
    if (kind === 'sticky') {
      set(el, 'position', 'relative');
      set(el, 'top', 'auto');
      set(el, 'bottom', 'auto');
      pinned++;
      continue;
    }
    if (rect.width === 0 || rect.height === 0 || rect.bottom <= 0 || rect.top >= view) {
      set(el, 'display', 'none');
      hidden++;
      continue;
    }
    set(el, 'position', 'absolute');
    set(el, 'top', rect.top + 'px');
    set(el, 'left', rect.left + 'px');
    set(el, 'right', 'auto');
    set(el, 'bottom', 'auto');
    set(el, 'width', rect.width + 'px');
    set(el, 'height', rect.height + 'px');
    // Where it stands in the first screen is its place in the page; an ancestor with a position of its own (or a
    // page that did not scroll back up) moves it: put it back there.
    const now = el.getBoundingClientRect();
    const down = now.top + window.scrollY - rect.top;
    const right = now.left + window.scrollX - rect.left;
    if (Math.abs(down) > 0.5) set(el, 'top', (rect.top - down) + 'px');
    if (Math.abs(right) > 0.5) set(el, 'left', (rect.left - right) + 'px');
    pinned++;
  }
  return [pinned, hidden];
}
"""

#: What the page says of its price beside its text (MARK-5 AC-19, EC-13): the shop's data (JSON-LD, microdata, the
#: product meta tags) and the texts shown struck through.
FACTS = r"""
(most) => {
  const ld = [...document.querySelectorAll('script[type="application/ld+json"]')].slice(0, 30)
    .map((el) => (el.textContent || '').slice(0, 500000));
  const metas = [...document.querySelectorAll('meta[property], meta[name]')]
    .map((el) => [el.getAttribute('property') || el.getAttribute('name') || '', el.getAttribute('content') || ''])
    .filter(([name]) => /price|currency/i.test(name)).slice(0, 50);
  const props = [...document.querySelectorAll('[itemprop="price"], [itemprop="priceCurrency"], [itemprop="lowPrice"]')]
    .slice(0, 100).map((el) => [el.getAttribute('itemprop'), el.hasAttribute('content')
      ? el.getAttribute('content') : (el.innerText || el.textContent || '').trim().slice(0, 100)]);
  const struck = [];
  for (const el of document.querySelectorAll('body *')) {
    if (struck.length >= most) break;
    const tag = el.tagName;
    const line = tag === 'DEL' || tag === 'S' || tag === 'STRIKE'
      || (getComputedStyle(el).textDecorationLine || '').includes('line-through');
    if (!line) continue;
    const text = (el.innerText || el.textContent || '').trim();
    if (text && text.length <= 100) struck.push(text);
  }
  return { ld, metas, props, struck };
}
"""

#: The blocks of the page: [x, y, width, height, selector, text]; and where each asked area lies.
BOXES = r"""
([most, areas, textMost]) => {
  const selectorOf = (el) => {
    const parts = [];
    while (el && el.nodeType === 1 && el !== document.body && el !== document.documentElement) {
      const plain = el.id && /^[A-Za-z][\w-]{0,63}$/.test(el.id) && !/\d{4,}/.test(el.id);
      if (plain && document.querySelectorAll('#' + CSS.escape(el.id)).length === 1) {
        parts.unshift('#' + el.id);
        return parts.join(' > ');
      }
      let n = 1;
      for (let s = el.previousElementSibling; s; s = s.previousElementSibling) if (s.tagName === el.tagName) n++;
      parts.unshift(el.tagName.toLowerCase() + ':nth-of-type(' + n + ')');
      el = el.parentElement;
    }
    parts.unshift('body');
    return parts.join(' > ');
  };
  const skip = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'svg', 'path', 'BR', 'HTML', 'BODY', 'HEAD']);
  const boxes = [];
  for (const el of document.querySelectorAll('body *')) {
    if (boxes.length >= most) break;
    if (skip.has(el.tagName)) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 24 || r.height < 12) continue;
    const style = getComputedStyle(el);
    if (style.visibility === 'hidden' || style.display === 'none' || Number(style.opacity) === 0) continue;
    const text = (el.innerText || '').trim();
    if (!text) continue;
    boxes.push([Math.round(r.left + scrollX), Math.round(r.top + scrollY), Math.round(r.width),
                Math.round(r.height), selectorOf(el), text.slice(0, textMost)]);
  }
  const found = {};
  const marks = {};
  for (const sel of areas) {
    let el = null;
    try { el = document.querySelector(sel); } catch (e) { el = null; }
    if (!el) { found[sel] = null; continue; }
    found[sel] = (el.innerText || el.textContent || '').trim();
    const r = el.getBoundingClientRect();
    marks[sel] = [Math.round(r.left + scrollX), Math.round(r.top + scrollY), Math.round(r.width), Math.round(r.height)];
  }
  return [boxes, found, marks];
}
"""


def _guard() -> Callable[[Any], None]:
    """Only web addresses leave the page (and its own ``data:``/``blob:``); where they may go is the gate's."""

    def handle(route: Any) -> None:
        parts = urlsplit(route.request.url)
        scheme = parts.scheme.lower()
        if scheme in ("data", "blob", "about") or (scheme in ("http", "https") and parts.hostname):
            route.continue_()
        else:
            route.abort("blockedbyclient")

    return handle


def _visit(browser: Any, visit: Visit) -> Rendered:
    gate = browser_gate.Gate(visit.allow_home)
    try:
        context = browser.new_context(viewport={"width": SHOT_WIDTH, "height": VIEW_HEIGHT}, service_workers="block",
                                      accept_downloads=False, locale="de-DE", java_script_enabled=True,
                                      user_agent=None, proxy={"server": gate.address, "bypass": ""})
        try:
            return _in_context(context, gate, visit)
        finally:
            context.close()
    finally:
        gate.close()


def _in_context(context: Any, gate: browser_gate.Gate, visit: Visit) -> Rendered:
    context.route("**/*", _guard())
    try:
        context.route_web_socket("**/*", lambda _socket: None)
    except Exception:  # noqa: BLE001, S110 (an older Playwright without WebSocket routes: nothing more to close)
        pass
    page = context.new_page()
    page.set_default_timeout(LOAD_MS)
    answers: list[Any] = []
    if HTML in visit.copies:
        page.on("response", lambda response: answers.append(response)
                if response.request.resource_type in _KEPT_TYPES else None)
    status = None
    try:
        response = page.goto(visit.url, wait_until="load", timeout=LOAD_MS)
        status = response.status if response is not None else None
        if response is not None and response.headers.get(browser_gate.REFUSED_HEADER.lower()):
            # The page itself (or where it led) lies in the home network: nothing of it is kept (EC-4).
            return Rendered(error="local", final_url=response.url)
    except Exception as problem:  # noqa: BLE001 (a page that never finishes loading still shows what it has)
        if "Timeout" not in type(problem).__name__:
            if gate.blocked:
                # An HTTPS address (or a redirect to one) the gate refused: the tunnel failed.
                return Rendered(error="local", final_url=visit.url)
            logger.info("Browser could not open the page reason=%s", type(problem).__name__)
            return Rendered(error="no_answer", final_url=visit.url)
    try:
        page.wait_for_load_state("networkidle", timeout=5000)
    except Exception:  # noqa: BLE001, S110 (pages that keep polling never go idle)
        pass
    page.evaluate(HIDE_CONSENT)
    height = int(page.evaluate(SCROLL, SHOT_MOST) or VIEW_HEIGHT)
    page.evaluate(HIDE_CONSENT)
    text = page_text.tidy(str(page.evaluate("() => document.body ? document.body.innerText : ''") or ""))
    facts = page.evaluate(FACTS, STRUCK_MOST)
    page.evaluate(PIN_FIXED, VIEW_HEIGHT)
    height = int(page.evaluate("() => document.documentElement.scrollHeight") or height)
    boxes, found, marks = page.evaluate(BOXES, [BOXES_MOST, list(visit.areas), BOX_TEXT_MOST])
    cut = height > SHOT_MOST
    shot_height = max(1, min(height, SHOT_MOST))
    shot = page.screenshot(type="jpeg", quality=JPEG_QUALITY, full_page=True,
                           clip={"x": 0, "y": 0, "width": SHOT_WIDTH, "height": shot_height})
    title = str(page.title() or "")
    rendered = Rendered(final_url=page.url, status=status, text=text, title=" ".join(title.split())[:500],
                        shot=shot, shot_cut=cut, shot_size=(SHOT_WIDTH, shot_height), boxes=boxes,
                        areas={key: (page_text.tidy(value) if isinstance(value, str) else None)
                               for key, value in dict(found).items()},
                        marks={key: list(value) for key, value in dict(marks).items()},
                        facts=facts if isinstance(facts, dict) else None)
    if HTML in visit.copies:
        rendered.html, rendered.html_missing = _copy(lambda: _html_copy(page, answers, rendered.title))
    if PDF in visit.copies:
        rendered.pdf, rendered.pdf_missing = _copy(lambda: _pdf_copy(page))
    return rendered


def _copy(make: Callable[[], bytes]) -> tuple[bytes | None, str]:
    """One copy of the page, or why there is none (MARK-24 EC-2, EC-3); the visit goes on either way."""
    try:
        data = make()
    except Exception as problem:  # noqa: BLE001 (any failure of a copy leaves the version without it, EC-3)
        logger.info("A copy of the page failed reason=%s", type(problem).__name__)
        return None, "failed"
    if len(data) > COPY_MOST:
        return None, "too_large"
    return data, ""


def _html_copy(page: Any, answers: list[Any], title: str) -> bytes:
    resources = page_copy.Resources()
    for response in answers:
        try:
            if response.status >= 400 or response.headers.get(browser_gate.REFUSED_HEADER.lower()):
                continue
            body = response.body()
        except Exception:  # noqa: BLE001, S112 (an answer the browser no longer holds is missing in the copy)
            continue
        kind = response.headers.get("content-type", "")
        resources.add(response.url, kind, body)
        if response.request.url != response.url:
            resources.add(response.request.url, kind, body)
    snapshot = page.evaluate(page_copy.SNAPSHOT)
    return page_copy.build(snapshot if isinstance(snapshot, dict) else {}, resources, title)


def _pdf_copy(page: Any) -> bytes:
    page.emulate_media(media="screen")
    return bytes(page.pdf(format="A4", print_background=True, scale=PDF_SCALE,
                          margin={"top": "0", "right": "0", "bottom": "0", "left": "0"}))


def _children(pid: int) -> list[int]:
    """``pid`` and every process below it (Linux, from /proc; elsewhere just ``pid``)."""
    parents: dict[int, int] = {}
    for entry in Path("/proc").glob("[0-9]*"):
        try:
            fields = (entry / "stat").read_text().rsplit(")", 1)[1].split()
            parents[int(entry.name)] = int(fields[1])
        except (OSError, IndexError, ValueError):
            continue
    found = [pid]
    for each in found:
        found.extend(child for child, parent in parents.items() if parent == each and child not in found)
    return found


def _marked(marker: str) -> list[int]:
    """The Chromium processes started with ``marker`` on their command line."""
    found: list[int] = []
    for entry in Path("/proc").glob("[0-9]*"):
        try:
            line = (entry / "cmdline").read_bytes()
        except OSError:
            continue
        if marker.encode() in line:
            found.append(int(entry.name))
    return found


def _kill_marked(marker: str) -> int:
    """Ends the browser started with ``marker`` and everything below it; answers how many processes."""
    gone = 0
    for pid in _marked(marker):
        for each in reversed(_children(pid)):
            try:
                os.kill(each, signal.SIGKILL)
                gone += 1
            except OSError:
                pass
    return gone


class _Chromium:
    """The browser thread: a queue of visits, one at a time. A visit that hangs (a page that loops forever, EC-11)
    ends the browser; the thread gets free and starts a new one for the next page. A thread that does not get free
    is left behind with its queue, and a new thread takes over."""

    def __init__(self) -> None:
        self.jobs: queue.Queue[tuple[Visit, dict[str, Any], threading.Event]] = queue.Queue()
        self.thread: threading.Thread | None = None
        self.lock = threading.Lock()
        self.state = "none"
        self.checked = False
        self.marker = ""

    def available(self) -> bool:
        if not self.checked:
            try:
                import playwright.sync_api  # noqa: F401

                self.state = "idle"
            except ImportError:
                self.state = "none"
            self.checked = True
        return self.state != "none"

    def _run(self, jobs: queue.Queue[tuple[Visit, dict[str, Any], threading.Event]]) -> None:
        from playwright.sync_api import sync_playwright

        playwright: Any = None
        browser: Any = None
        pages = 0
        last = time.monotonic()

        def end() -> None:
            nonlocal playwright, browser
            for step in (lambda: browser.close() if browser is not None else None,
                         lambda: playwright.stop() if playwright is not None else None):
                try:
                    step()
                except Exception:  # noqa: BLE001, S110 (a browser that died is gone either way)
                    pass
            browser = playwright = None

        while True:
            try:
                visit, answer, done = jobs.get(timeout=30)
            except queue.Empty:
                if browser is not None and time.monotonic() - last > IDLE_SECONDS:
                    end()
                    self.state = "idle"
                continue
            if jobs is not self.jobs:
                # Left behind after hanging: the new thread has the work now.
                end()
                done.set()
                return
            last = time.monotonic()
            try:
                if browser is None or pages >= PAGES_PER_RUN or not browser.is_connected():
                    end()
                    playwright = sync_playwright().start()
                    marker = f"--nexmark-run={secrets.token_hex(8)}"
                    try:
                        browser = playwright.chromium.launch(headless=True, args=[*LAUNCH_ARGS, marker],
                                                             proxy={"server": CLOSED_PROXY})
                    except Exception as problem:  # noqa: BLE001 (any reason: the entry says it, EC-10)
                        end()
                        missing = "Executable doesn't exist" in str(problem)
                        self.state = "none" if missing else "stopped"
                        logger.error("The page browser does not start: %s", str(problem).splitlines()[0][:300])
                        answer["result"] = Rendered(error="browser_missing" if missing else "browser_failed",
                                                    final_url=visit.url)
                        continue
                    self.marker = marker
                    pages = 0
                    self.state = "running"
                pages += 1
                answer["result"] = _visit(browser, visit)
            except Exception as problem:  # noqa: BLE001 (one page must not end the thread)
                logger.warning("The page browser failed on a page reason=%s", type(problem).__name__)
                answer["result"] = Rendered(error="browser_failed", final_url=visit.url)
                try:
                    alive = browser is not None and browser.is_connected()
                except Exception:  # noqa: BLE001
                    alive = False
                if not alive:
                    end()
            finally:
                done.set()

    def render(self, visit: Visit) -> Rendered:
        if not self.available():
            return Rendered(error="browser_missing", final_url=visit.url)
        with self.lock:
            if self.thread is None or not self.thread.is_alive():
                self.jobs = queue.Queue()
                self.thread = threading.Thread(target=self._run, args=(self.jobs,), name="nexmark-browser",
                                               daemon=True)
                self.thread.start()
            jobs = self.jobs
        answer: dict[str, Any] = {}
        done = threading.Event()
        jobs.put((visit, answer, done))
        if done.wait(VISIT_SECONDS):
            return answer.get("result") or Rendered(error="browser_failed", final_url=visit.url)
        logger.warning("The page browser hung on a page and is ended host=%s", urlsplit(visit.url).hostname)
        with self.lock:
            if jobs is self.jobs:
                _kill_marked(self.marker)
        if not done.wait(FREE_SECONDS):
            with self.lock:
                if jobs is self.jobs:
                    logger.error("The page browser thread did not get free; a new one takes over")
                    self.jobs = queue.Queue()
                    self.thread = None
        return Rendered(error="browser_failed", final_url=visit.url)


_chromium = _Chromium()


def _chromium_render(visit: Visit) -> Rendered:
    return _chromium.render(visit)


#: Opens a page (tests put a stand-in here that needs no Chromium).
ENGINE: list[Callable[[Visit], Rendered]] = [_chromium_render]


def render(url: str, *, allow_home: bool, areas: tuple[str, ...] = (), enabled: bool = True,
           copies: tuple[str, ...] = ()) -> Rendered:
    if not enabled:
        return Rendered(error="browser_off", final_url=url)
    return ENGINE[0](Visit(url=url, allow_home=allow_home, areas=tuple(areas), copies=tuple(copies)))


def state() -> str:
    """For the numbers of MARK-18: ``running`` (ready or at work), ``stopped`` (did not start), ``none`` (not
    installed). ``off`` comes from the operator's switch (``check_keep.metrics``)."""
    if ENGINE[0] is not _chromium_render:
        return "running"
    if not _chromium.available():
        return "none"
    return "stopped" if _chromium.state == "stopped" else "running"


def thumbnail(data: bytes, width: int = 640, height: int = 400) -> bytes | None:
    """A JPEG of the top of a picture or screenshot, ``width`` × ``height`` at most (the entry's preview)."""
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as image:
            # A JPEG is decoded at the smallest scale still as wide as the preview: a large picture never fills the
            # memory (MARK-32 review B6). Other kinds ignore it.
            image.draft("RGB", (width, height))
            image.load()
            picture = image.convert("RGB")
    except Exception:  # noqa: BLE001 (not a picture Pillow knows)
        return None
    ratio = width / max(1, picture.width)
    if ratio < 1:
        picture = picture.resize((width, max(1, int(picture.height * ratio))))
    if picture.height > height and picture.width >= picture.height * 0.5:
        picture = picture.crop((0, 0, picture.width, height))
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=80)
    return out.getvalue()
