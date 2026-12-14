"""MARK-36 in a real Chromium: the built page (``frontend/dist``, ``npm run build`` first) against this test's server.
"Archivkopien neu anlegen …" in the menu of a list opens the dialog with the count, the box for the sublists and the
room; "Neu archivieren" starts the job and the bar over the page shows its progress; on a phone the bar is one line;
the operator sees "Archiv verwalten" and "Warteschlange" under Prüfen und Aufbewahren. With ``NEXMARK_SHOTS`` set to a
folder, the pages are photographed there (light, dark, phone). Runs only with ``NEXMARK_TEST_BROWSER=1``."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.db import SessionLocal
from app.models_archive import MANUAL
from app.models_entries import Entry
from app.security import SESSION_COOKIE
from app.services import browser, settings_service

from .test_mark4 import Engine, _list, _save, _versions, make_site
from .test_mark24_browser import web  # noqa: F401  (fixture)
from .test_mark26_browser import _session, served  # noqa: F401  (fixture)
from .test_mark36 import _pages, _settle

pytestmark = pytest.mark.skipif(not os.environ.get("NEXMARK_TEST_BROWSER"), reason="needs Chromium")


@pytest.fixture
def site():
    return make_site()


@pytest.fixture
def engine() -> Engine:
    made = Engine()
    browser.ENGINE[0] = made
    return made


def _shot(page, name: str) -> None:
    folder = os.environ.get("NEXMARK_SHOTS")
    if folder:
        Path(folder).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(folder) / f"{name}.png"), full_page=False)


def test_ac1_ac4_ac7_ac13_ac3_dialog_bar_phone_and_the_operators_cards(client, account, site, engine, served):  # noqa: F811
    """MARK-36 AC-1, AC-4, AC-7, AC-13, AC-3, AC-9 in Chromium."""
    from playwright.sync_api import sync_playwright

    top = _list(client, "Rezepte")
    below = _list(client, "Suppen", parent_id=top["id"])
    _pages(site, client, 3, top["id"])
    _pages(site, client, 2, below["id"], prefix="suppe")
    _settle()
    with SessionLocal() as db:
        assert db.query(Entry).count() == 5
    problems: list[str] = []
    seen: dict[str, object] = {}
    with sync_playwright() as driver:
        chromium = driver.chromium.launch()
        try:
            for scheme in ("light", "dark"):
                context = chromium.new_context(viewport={"width": 1280, "height": 860}, locale="de-DE", color_scheme=scheme)
                context.add_cookies([{"name": SESSION_COOKIE, "value": _session(account.id), "url": served}])
                page = context.new_page()
                page.on("pageerror", lambda error: problems.append(str(error)))
                page.goto(f"{served}/lists/{top['id']}")
                page.click('[data-testid="list-more"]')
                page.click('[data-testid="list-menu-rearchive"]')
                page.wait_for_selector('[data-testid="rearchive-question"]')
                seen[f"question-{scheme}"] = page.inner_text('[data-testid="rearchive-question"]')
                seen[f"box-{scheme}"] = page.locator('[data-testid="rearchive-sublists"]').count()
                if scheme == "light":
                    page.click('[data-testid="rearchive-sublists"]')
                    page.wait_for_function(
                        "document.querySelector('[data-testid=\"rearchive-question\"]').textContent.startsWith('5 ')")
                    seen["question-sublists"] = page.inner_text('[data-testid="rearchive-question"]')
                _shot(page, f"dialog-{scheme}")
                if scheme == "light":
                    page.click('[data-testid="rearchive-start"]')
                else:
                    page.click('[data-testid="rearchive-cancel"]')
                page.wait_for_selector('[data-testid="rearchive-job-text"]')
                seen[f"bar-{scheme}"] = page.inner_text('[data-testid="rearchive-job-text"]')
                _shot(page, f"bar-{scheme}")
                page.goto(f"{served}/settings/check-keep")
                page.wait_for_selector('[data-testid="rearchive-queue-head-waiting"]')
                page.locator('[data-testid="rearchive-manage"]').scroll_into_view_if_needed()
                seen[f"jobs-{scheme}"] = page.locator('[data-testid="rearchive-jobs-row"]').count()
                seen[f"waiting-{scheme}"] = page.inner_text('[data-testid="rearchive-queue-head-waiting"]')
                _shot(page, f"cards-{scheme}")
                page.locator('[data-testid="rearchive-queue"]').scroll_into_view_if_needed()
                _shot(page, f"queue-{scheme}")
                context.close()
            phone = chromium.new_context(viewport={"width": 390, "height": 844}, locale="de-DE", is_mobile=True,
                                         has_touch=True)
            phone.add_cookies([{"name": SESSION_COOKIE, "value": _session(account.id), "url": served}])
            page = phone.new_page()
            page.on("pageerror", lambda error: problems.append(str(error)))
            page.goto(f"{served}/lists/{top['id']}")
            page.wait_for_selector('[data-testid="rearchive-job-text"]')
            line = page.locator('[data-testid="rearchive-job-text"]')
            seen["phone-bar"] = line.inner_text()
            seen["phone-lines"] = page.evaluate(
                "(() => { const node = document.querySelector('[data-testid=\"rearchive-job-text\"]');"
                " return Math.round(node.getBoundingClientRect().height / parseFloat(getComputedStyle(node).lineHeight)) })()")
            seen["phone-cancel"] = page.locator('[data-testid="rearchive-job-cancel"]').is_visible()
            _shot(page, "bar-phone")
            phone.close()
        finally:
            chromium.close()
    assert problems == []
    assert seen["question-light"] == "3 Einträge neu archivieren?"
    assert seen["box-light"] == 1 and seen["box-dark"] == 1
    assert seen["question-sublists"] == "5 Einträge neu archivieren?"
    assert str(seen["bar-light"]).startswith("Archivkopien werden neu angelegt: 0 von 5")
    assert seen["jobs-light"] == 1
    assert seen["waiting-light"] == "Wartend (5)"
    assert seen["phone-bar"] == "Neu archivieren: 0 von 5"
    assert seen["phone-lines"] == 1
    assert seen["phone-cancel"] is True


def test_ac8_a_jobs_version_has_the_pdf_and_html_copies_switched_on_after_saving(client, account, site, web):  # noqa: F811
    """MARK-36 AC-8 with Chromium: an entry saved without copies gets a version with PDF and HTML from a job after the
    operator switched both on (MARK-24)."""
    with SessionLocal() as db:
        settings_service.save(db, {"page_browser": True, "page_pdf": False, "page_html": False})
        db.commit()
    url = "http://haus.example/seite"
    site.add(url, b"<html><head><title>Ferienhaus</title></head><body><h1>Ferienhaus am See</h1></body></html>")
    made = _list(client, "Reisen")
    entry = _save(client, url, made["id"])["id"]
    _settle()
    [first] = _versions(entry)
    assert first.pdf_bytes == 0 and first.html_bytes == 0
    with SessionLocal() as db:
        settings_service.save(db, {"page_pdf": True, "page_html": True})
        db.commit()
    answer = client.post("/api/rearchive", json={"list_id": made["id"]})
    assert answer.status_code == 201, answer.text
    _settle()
    versions = _versions(entry)
    assert len(versions) == 2
    newest = versions[-1]
    assert newest.reason == MANUAL
    assert newest.pdf_bytes > 0 and newest.pdf_missing == ""
    assert newest.html_bytes > 0 and newest.html_missing == ""
