"""MARK-24 with the real page browser: a page with a picture, a style sheet, a font, a script, ``on…`` attributes, a
form, a meta refresh and a picture in the home network becomes a PDF and one HTML file; the HTML holds the picture,
the style and the font, runs nothing, loads nothing, and nothing came from the home network (the gate, EC-1). Runs only
with ``NEXMARK_TEST_BROWSER=1``."""

from __future__ import annotations

import os

import pytest

from app.services import browser, browser_gate, netguard

from .test_mark4_browser import PUBLIC, _png, _start

pytestmark = pytest.mark.skipif(not os.environ.get("NEXMARK_TEST_BROWSER"), reason="needs Chromium")

FONT = b"wOF2" + b"\x00" * 60


@pytest.fixture
def web():
    inside = _start({"/geheim.png": (200, {"Content-Type": "image/png"}, _png())})
    port = inside.server_address[1]
    page = (
        "<!DOCTYPE html><html><head><title>Ferienhaus</title>"
        "<link rel='stylesheet' href='/style.css'><meta http-equiv='refresh' content='60;url=/anderswo'></head>"
        "<body onload=\"document.title='lief'\"><h1 class='kopf'>Ferienhaus am See</h1>"
        "<img id='bild' src='/bild.png' width='20' height='20' alt='Bild'>"
        f"<img src='http://intern.example:{port}/geheim.png' alt='Innen'>"
        "<p onclick='alert(1)'>Text mit Klick</p><a href='javascript:alert(2)'>böse</a>"
        "<form action='/senden'><input name='q'></form>"
        "<script>document.body.insertAdjacentHTML('beforeend', '<p id=gebaut>Vom Skript gebaut</p>')</script>"
        "</body></html>"
    ).encode()
    css = (b"@font-face { font-family: Haus; src: url(/haus.woff2) format('woff2') }"
           b" .kopf { font-family: Haus; color: rgb(10, 20, 30); background: url(/bild.png) }")
    outside = _start({
        "/seite": (200, {"Content-Type": "text/html; charset=utf-8"}, page),
        "/style.css": (200, {"Content-Type": "text/css"}, css),
        "/bild.png": (200, {"Content-Type": "image/png"}, _png()),
        "/haus.woff2": (200, {"Content-Type": "font/woff2"}, FONT),
    })

    def resolve(host: str, port_: int) -> list[str]:
        return ["127.0.0.1"] if host == "intern.example" else [PUBLIC]

    netguard.RESOLVE[0] = resolve
    browser.ENGINE[0] = browser._chromium_render
    browser_gate.DIAL[0] = (lambda address, port_: ("127.0.0.1", outside.server_address[1]) if address == PUBLIC
                            else (address, port_))
    yield {"inside": inside}
    browser_gate.DIAL[0] = browser_gate._dial
    netguard.RESOLVE[0] = netguard._resolve
    for server in (inside, outside):
        server.shutdown()
        server.server_close()


def test_ac1_ac2_ec1_ec5_the_page_as_pdf_and_as_one_html_file(web):
    """MARK-24 AC-1, AC-2, EC-1, EC-5 with Chromium: the PDF is a PDF; the HTML holds picture, style and font as
    ``data:``, shows what the script built, and keeps no script, no ``on…``, no ``javascript:``, no form target, no
    refresh; the picture in the home network was never fetched."""
    found = browser.render("http://haus.example/seite", allow_home=False, copies=("pdf", "html"))
    assert found.error == "" and found.shot is not None
    assert found.pdf is not None and found.pdf.startswith(b"%PDF") and found.pdf_missing == ""
    assert found.html is not None and found.html_missing == ""
    page = found.html.decode("utf-8")
    lower = page.lower()
    assert "Ferienhaus am See" in page and "Vom Skript gebaut" in page
    assert page.count("data:image/png;base64,") >= 2  # the picture and the background
    assert "data:font/woff2;base64," in page and "rgb(10, 20, 30)" in page
    for bad in ("<script", "onclick", "onload", "javascript:", "action=", "refresh", "intern.example"):
        assert bad not in lower, bad
    assert '<img alt="Innen">' in page
    assert web["inside"].hits == []


def test_ac1_without_copies_asked_nothing_is_made(web):
    """MARK-24 AC-5: a visit without copies makes none."""
    found = browser.render("http://haus.example/seite", allow_home=False)
    assert found.error == "" and found.pdf is None and found.html is None
