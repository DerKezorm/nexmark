"""MARK-4 with the real page browser (Chromium through Playwright) against a server in a thread on 127.0.0.1: the
whole page in the screenshot, the cut at the greatest height, a page built by JavaScript, a cookie question hidden and
the home-network wall for the page itself, its redirects, its pictures and names that point inside (DNS rebinding
included), and a page that loops forever. Runs only with ``NEXMARK_TEST_BROWSER=1`` (Chromium must be
installed: ``python -m playwright install chromium``)."""

from __future__ import annotations

import io
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from PIL import Image

from app.models_archive import SHOT_MOST, SHOT_WIDTH
from app.services import browser, netguard

pytestmark = pytest.mark.skipif(not os.environ.get("NEXMARK_TEST_BROWSER"), reason="needs Chromium")

PAGES = {
    "/tall": "<html><body style='margin:0'><div style='height:2700px;background:#eef'>Oben</div>"
             "<p id='bottom'>Ganz unten steht der Preis 1.090 €</p></body></html>",
    "/long": "<html><body style='margin:0'><div style='height:20000px'>Sehr lang</div><p>Ende</p></body></html>",
    "/js": "<html><body><div id='root'></div><script>document.getElementById('root').innerText ="
           " 'Erst im Browser gebaut: Termine im Juli buchbar'</script></body></html>",
    # A page that scrolls smoothly, with a fixed header, a sticky bar and a fixed bar at the bottom (MARK-4 EC-13).
    "/fixed": "<html style='scroll-behavior:smooth'><body style='margin:0'>"
              "<header style='position:fixed;top:0;left:0;right:0;height:60px;background:rgb(255,0,0);z-index:9'>"
              "Kopf</header><div style='height:300px'></div>"
              "<nav style='position:sticky;top:0;height:50px;background:rgb(0,0,255)'>Leiste</nav>"
              "<div style='height:4000px'>Artikel</div>"
              "<div style='position:fixed;bottom:0;left:0;right:0;height:40px;background:rgb(0,160,0)'>Newsletter"
              "</div></body></html>",
    # The same parts on a page that will not scroll back up (it puts the reader back where they were).
    "/fixed-stays": "<html><body style='margin:0'>"
                    "<header style='position:fixed;top:0;left:0;right:0;height:60px;background:rgb(255,0,0)'>Kopf"
                    "</header><div style='height:300px'></div>"
                    "<nav style='position:sticky;top:0;height:50px;background:rgb(0,0,255)'>Leiste</nav>"
                    "<div style='height:4000px'>Artikel</div><script>addEventListener('scroll', () => {"
                    "if (scrollY > 2000) document.body.dataset.read = '1';"
                    "if (document.body.dataset.read && scrollY < 1200) scrollTo(0, 1200); })</script></body></html>",
    # A shop page whose data a script writes and whose recommended price is struck through (MARK-5 AC-19, EC-13).
    "/shop": "<html><body><p><span style='text-decoration:line-through'>999,– €</span> 749,- €</p><script>"
             "const s = document.createElement('script'); s.type = 'application/ld+json'; s.textContent = "
             "JSON.stringify({'@type': 'Product', offers: {'@type': 'Offer', price: '749.00', priceCurrency: 'EUR'}});"
             "document.head.appendChild(s)</script></body></html>",
    "/cookie": "<html><body><main><h1>Ferienhaus</h1><p>Am See</p></main><div id='cookie-banner' "
               "style='position:fixed;bottom:0;left:0;right:0;height:200px;background:#000;color:#fff'>"
               "Wir nutzen Cookies. Alle akzeptieren</div></body></html>",
}


class _Pages(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = PAGES.get(self.path, "<html><body>nichts</body></html>").encode()
        self.send_response(200 if self.path in PAGES else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:
        pass


@pytest.fixture(scope="module")
def pages():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Pages)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


@pytest.fixture(autouse=True)
def real_browser():
    browser.ENGINE[0] = browser._chromium_render
    netguard.RESOLVE[0] = netguard._resolve
    yield


def _height(shot: bytes) -> int:
    with Image.open(io.BytesIO(shot)) as image:
        return image.height


def test_ac11_the_screenshot_shows_the_whole_page(pages):
    """MARK-4 AC-11: a page of three screen heights is in the screenshot as a whole."""
    found = browser.render(f"{pages}/tall", allow_home=True)
    assert found.error == "" and found.shot is not None and not found.shot_cut
    assert _height(found.shot) >= 2700 and found.shot_size[0] == SHOT_WIDTH
    assert "Ganz unten steht der Preis" in found.text


def test_ec3_a_very_long_page_is_cut_at_the_greatest_height(pages):
    """MARK-4 EC-3: longer than ``SHOT_MOST``: the screenshot ends there and says so."""
    found = browser.render(f"{pages}/long", allow_home=True)
    assert found.shot_cut is True and found.shot_size[1] == SHOT_MOST
    assert found.shot is not None and _height(found.shot) == SHOT_MOST


def test_ac2_a_page_built_by_javascript_has_its_text_in_the_browser(pages):
    """MARK-4 AC-2: the browser runs the page's script; its text is there."""
    found = browser.render(f"{pages}/js", allow_home=True, areas=("#root",))
    assert "Termine im Juli buchbar" in found.text
    assert found.areas["#root"] == "Erst im Browser gebaut: Termine im Juli buchbar"


def test_ac9_a_cookie_question_is_hidden(pages):
    """MARK-4 AC-9: a fixed cookie question is hidden before text and screenshot."""
    found = browser.render(f"{pages}/cookie", allow_home=True)
    assert "Ferienhaus" in found.text and "Cookies" not in found.text


def _rows(shot: bytes, colour: tuple[int, int, int]) -> list[int]:
    """The rows (every 10 px, in the middle) where the screenshot has that colour."""
    with Image.open(io.BytesIO(shot)) as image:
        picture = image.convert("RGB")
        found = []
        for y in range(0, picture.height, 10):
            pixel = picture.getpixel((picture.width // 2, y))
            if all(abs(pixel[at] - colour[at]) < 60 for at in range(3)):
                found.append(y)
        return found


def test_ec13_fixed_and_sticky_parts_stand_once_at_the_top(pages):
    """MARK-4 EC-13 (Testbefund T2): on a page that scrolls smoothly, a fixed header, a sticky bar and a fixed bar at
    the bottom stand once, where they are in the first screen, not in the middle of the whole-page screenshot."""
    found = browser.render(f"{pages}/fixed", allow_home=True)
    assert found.error == "" and found.shot is not None and found.shot_size[1] >= 4000
    header, bar, bottom = (_rows(found.shot, colour) for colour in ((255, 0, 0), (0, 0, 255), (0, 160, 0)))
    assert header and max(header) < 60
    assert bar and min(bar) >= 300 and max(bar) < 350
    assert bottom and min(bottom) >= browser.VIEW_HEIGHT - 40 and max(bottom) < browser.VIEW_HEIGHT
    stays = browser.render(f"{pages}/fixed-stays", allow_home=True)
    header, bar = (_rows(stays.shot, colour) for colour in ((255, 0, 0), (0, 0, 255)))
    assert header and max(header) < 60
    assert bar and min(bar) >= 300 and max(bar) < 350


def test_mark5_ac19_ec13_the_browser_reads_the_shops_data_and_the_struck_price(pages):
    """MARK-5 AC-19, EC-13 (Testbefund T8): the shop's data a script wrote and a price struck through by CSS, as the
    browser sees them."""
    from app.services import prices

    found = browser.render(f"{pages}/shop", allow_home=True)
    assert found.error == "" and found.facts is not None
    facts = prices.facts_of_parts(found.facts, found.text)
    assert facts.offer is not None and (facts.offer.value, facts.offer.currency) == (749.0, "€")
    assert 999.0 in facts.struck
    assert prices.main(found.text, area=True, facts=facts).value == 749.0


def test_ec4_the_browser_does_not_reach_the_home_network(pages):
    """MARK-4 EC-4: without the operator's allowance the browser's own requests into the home network are refused,
    and the reason is named."""
    found = browser.render(f"{pages}/tall", allow_home=False)
    assert found.error == "local" and found.shot is None and found.text == ""


# --- The gate: redirects, requests of the page and names into the home network (EC-4, MARK-18 EC-3) ------------------

PUBLIC = "93.184.216.34"


class _Recorder(BaseHTTPRequestHandler):
    """A tiny server whose pages come from ``self.server.pages`` (path → status, headers, body); counts every hit."""

    def do_GET(self) -> None:
        self.server.hits.append(self.path)  # type: ignore[attr-defined]
        found = self.server.pages.get(self.path.split("?")[0])  # type: ignore[attr-defined]
        if found is None:
            status, headers, body = 404, {"Content-Type": "text/html"}, b"<html><body>nichts</body></html>"
        else:
            status, headers, body = found(self.server) if callable(found) else found
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:
        pass


def _start(pages: dict) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Recorder)
    server.pages = pages  # type: ignore[attr-defined]
    server.hits = []  # type: ignore[attr-defined]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _html(body: str) -> tuple[int, dict, bytes]:
    return 200, {"Content-Type": "text/html; charset=utf-8"}, f"<html><body>{body}</body></html>".encode()


@pytest.fixture
def web():
    """A "public" website (behind the address ``PUBLIC``, played on 127.0.0.1 through ``browser_gate.DIAL``) and a
    server in the home network that must never be reached without the operator's allowance."""
    from app.services import browser_gate

    inside = _start({"/geheim": _html("GEHEIM aus dem Heimnetz"),
                     "/geheim.png": (200, {"Content-Type": "image/png"}, _png())})
    port = inside.server_address[1]
    outside = _start({
        "/weiter": (302, {"Location": f"http://127.0.0.1:{port}/geheim"}, b""),
        "/bild": _html("Öffentliche Seite mit Bild <img src='/bounce' width='20' height='20'>"),
        "/bounce": (302, {"Location": f"http://127.0.0.1:{port}/geheim.png"}, b""),
        "/name": _html(f"Öffentliche Seite mit fremdem Bild <img src='http://intern.example:{port}/geheim.png'>"),
        "/wechsel": _html("Öffentliche Seite, deren Name gleich wechselt <img src='/pic.png'>"),
        "/pic.png": (200, {"Content-Type": "image/png"}, _png()),
        "/schleife": _html("Hier hängt gleich alles <script>setTimeout(() => { for (;;) {} }, 50)</script>"),
    })
    asked: dict[str, int] = {}

    def resolve(host: str, port_: int) -> list[str]:
        asked[host] = asked.get(host, 0) + 1
        if host == "intern.example":
            return ["127.0.0.1"]
        if host == "wechsel.example":
            # DNS rebinding: public at the first question, the home network after.
            return [PUBLIC] if asked[host] == 1 else ["127.0.0.1"]
        return [PUBLIC]

    netguard.RESOLVE[0] = resolve
    browser_gate.DIAL[0] = (lambda address, port_: ("127.0.0.1", outside.server_address[1]) if address == PUBLIC
                            else (address, port_))
    yield {"inside": inside, "port": port, "asked": asked}
    browser_gate.DIAL[0] = browser_gate._dial
    netguard.RESOLVE[0] = netguard._resolve
    for server in (inside, outside):
        server.shutdown()
        server.server_close()


def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (4, 4), (200, 30, 30)).save(out, "PNG")
    return out.getvalue()


def test_ec4_the_browser_does_not_follow_a_redirect_into_the_home_network(web):
    """MARK-4 EC-4, MARK-18 EC-3: a public page that answers 302 to 127.0.0.1 gives nothing of the inside; with the
    operator's allowance it is fetched."""
    found = browser.render("http://seite.example/weiter", allow_home=False)
    assert found.error == "local" and found.shot is None and "GEHEIM" not in found.text
    assert web["inside"].hits == []
    allowed = browser.render("http://seite.example/weiter", allow_home=True)
    assert allowed.error == "" and "GEHEIM aus dem Heimnetz" in allowed.text
    assert web["inside"].hits == ["/geheim"]


def test_ec4_a_picture_of_the_page_redirected_inside_is_not_fetched(web):
    """MARK-4 EC-4: an ``<img>`` whose address answers 302 into the home network stays empty; the page itself is
    kept with text and screenshot."""
    found = browser.render("http://seite.example/bild", allow_home=False)
    assert found.error == "" and found.shot is not None and "Öffentliche Seite mit Bild" in found.text
    assert web["inside"].hits == []


def test_ec4_mark18_ec3_a_name_that_points_inside_is_refused(web):
    """MARK-18 EC-3: a name that resolves to 127.0.0.1 is refused, as the page's own address and as a picture of a
    public page; the browser asks nexmark's resolver, never its own. Allowed, it is reached."""
    port = web["port"]
    direct = browser.render(f"http://intern.example:{port}/geheim", allow_home=False)
    assert direct.error == "local" and "GEHEIM" not in direct.text
    found = browser.render("http://seite.example/name", allow_home=False)
    assert found.error == "" and "fremdem Bild" in found.text
    assert web["inside"].hits == []
    allowed = browser.render(f"http://intern.example:{port}/geheim", allow_home=True)
    assert "GEHEIM aus dem Heimnetz" in allowed.text and web["inside"].hits == ["/geheim"]


def test_mark18_ec3_dns_rebinding_reaches_nothing_inside(web):
    """MARK-18 EC-3: a name that is public at the first question and points into the home network a moment later:
    every new connection is checked anew and goes to the address checked, so the second one is refused."""
    port = web["port"]
    found = browser.render(f"http://wechsel.example:{port}/wechsel", allow_home=False)
    assert "deren Name gleich wechselt" in found.text, (found.error, web["asked"])
    assert web["asked"]["wechsel.example"] >= 2
    assert web["inside"].hits == []


def test_ec11_a_page_that_loops_forever_ends_the_browser_and_the_next_page_works(web, monkeypatch):
    """MARK-4 EC-11: a script looping forever does not hold the browser: the visit ends with an error after
    ``VISIT_SECONDS``, the browser is ended, and the next page is fetched by a new one."""
    monkeypatch.setattr(browser, "VISIT_SECONDS", 10)
    first = browser.render("http://seite.example/bild", allow_home=False)
    assert first.error == ""
    marker = browser._chromium.marker
    assert browser._marked(marker)
    started = time.monotonic()
    hung = browser.render("http://seite.example/schleife", allow_home=False)
    assert hung.error == "browser_failed"
    assert time.monotonic() - started < 10 + browser.FREE_SECONDS + 5
    assert browser._marked(marker) == []
    after = browser.render("http://seite.example/bild", allow_home=False)
    assert after.error == "" and "Öffentliche Seite mit Bild" in after.text
    assert browser._chromium.marker != marker
