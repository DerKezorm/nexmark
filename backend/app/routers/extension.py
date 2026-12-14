"""The browser extension (MARK-13). Everything else it does goes through the routes the page uses too (entries, lists,
watchers), with its key in ``Authorization: Bearer nmk_…``.

For the extension (its key):

- ``GET /api/extension/hello`` (no sign-in): ``{app: "nexmark", version, api, min_extension_api}``; tells the extension
  that nexmark answers at an address and whether one of the two is too old.
- ``GET /api/extension/state``: account, this connection, the choices of "Tasten und Vorgaben", the lists it may write
  into (inbox first), "Zuletzt benutzt", the default list and the beats of this server.
- ``GET /api/extension/saved`` (``If-None-Match``): every saved address key with entry, list and "changed", for the
  comparison in the browser; 304 while nothing changed.
- ``POST /api/extension/save`` ``{url, list_id?, page_title?, watchers?}``: saves into the list or, without one, where a
  click on the symbol saves; ``state`` ``saved`` or ``already``, ``fallback`` names a list that was no longer writable.
- ``POST /api/extension/save-tabs`` ``{list_id, tabs: [{url, title}], key}`` (MARK-25): every tab of the window into
  one list, at most 100; answers ``{saved, already, failed: [{url, title, reason}], list}``. The same key again gives
  the first answer (EC-7); a list gone or only to be read answers ``list_gone``/``read_only`` and saves nothing.
- ``POST /api/extension/entries/{id}/list`` ``{list_id}``: another list for the entry just saved.
- ``POST /api/extension/entries/{id}/capture`` (MARK-32, form: ``shot`` JPEG, ``html``, ``url``, ``title``, ``key``):
  the visible part and the HTML of the page from the browser as a new version (reason ``browser``); needs
  "Bearbeiten" (403, another account's entry 404), 413 ``shot_too_big``/``html_too_big``, 429 ``too_many_captures``,
  507 ``no_room``. The same key again gives the first version. ``save`` takes ``capture: true`` when one follows.
- ``POST /api/extension/token`` ``{code, code_verifier}`` (no sign-in): the key after the account allowed it.
- ``DELETE /api/extension/connection``: "Trennen" from the popup.

For the page (browser session only): ``POST /api/extension/connect`` ``{code_challenge, name}`` (allow, answers the
code), ``GET /api/extension/connections``, ``DELETE /api/extension/connections/{id}``, ``GET``/``PUT
/api/extension/prefs`` ``{target, bell}``.
"""

from __future__ import annotations

import json
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.requests import ClientDisconnect

from ..db import SessionLocal
from ..deps import Account, DbSession, browser_only
from ..errors import error
from ..models import ApiToken
from ..models_archive import Version
from ..models_lists import EDIT
from ..services import apitokens, entries, extension, from_browser, once, scheduler, uploads
from .uploads import _Counted, _TooBig

router = APIRouter(prefix="/api/extension", tags=["extension"])


def _bearer(request: Request) -> str:
    header = request.headers.get("authorization", "")
    return header[7:].strip() if header[:7].lower() == "bearer " else ""


def _browser(request: Request) -> None:
    """Connecting and managing connected browsers is for the page in a signed-in browser, never for a key."""
    if _bearer(request):
        raise browser_only()


def _own_token(request: Request) -> ApiToken | None:
    token = _bearer(request)
    if not token:
        return None
    with SessionLocal() as db:
        found = apitokens.authenticate(db, token, (apitokens.TOKEN_EXTENSION,))
        if found is None:
            return None
        db.expunge(found[1])
        return found[1]


Browser = Annotated[None, Depends(_browser)]


class SaveIn(BaseModel):
    url: str = Field(default="", max_length=4096)
    list_id: int | None = None
    page_title: str | None = Field(default=None, max_length=2000)
    watchers: list[Any] | None = Field(default=None, max_length=10)
    key: str = Field(default="", max_length=64)
    #: MARK-32 AC-11: the page from the browser follows.
    capture: bool = False


class TabIn(BaseModel):
    url: str = Field(default="", max_length=4096)
    title: str = Field(default="", max_length=2000)


class TabsIn(BaseModel):
    list_id: int
    tabs: list[TabIn] = Field(default_factory=list, max_length=extension.TABS_MOST)
    key: str = Field(default="", max_length=64)


class ListIn(BaseModel):
    list_id: int


class TokenIn(BaseModel):
    code: str = Field(default="", max_length=200)
    code_verifier: str = Field(default="", max_length=200)


class ConnectIn(BaseModel):
    code_challenge: str = Field(default="", max_length=200)
    name: str = Field(default="", max_length=200)


class PrefsIn(BaseModel):
    target: int | str | None = None
    bell: bool | None = None
    capture_always: bool | None = None
    capture_lists: list[Any] | None = None


@router.get("/hello", summary="Whether nexmark answers here, and in which version (no sign-in)")
def hello() -> dict[str, Any]:
    return extension.hello()


@router.post("/token", summary="The extension's key for the code of the connect page (no sign-in)")
def token(body: TokenIn, response: Response, db: DbSession) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    account, row, secret = extension.redeem(db, body.code, body.code_verifier)
    return {"token": secret, "account": {"id": account.id, "name": account.name,
                                         "display_name": account.display_name or account.name},
            "connection": extension.connection_shown(row)}


@router.get("/state", summary="What the popup and the menus need to know")
def state(request: Request, account: Account, db: DbSession) -> dict[str, Any]:
    return extension.state(db, account, _own_token(request))


@router.get("/saved", summary="Every saved address key, for the comparison in the browser")
def saved(request: Request, account: Account, db: DbSession) -> Any:
    found = extension.saved_index(db, account.id)
    tag = f'"{found["tag"]}"'
    if request.headers.get("if-none-match") == tag:
        return Response(status_code=304, headers={"ETag": tag})
    return Response(content=_json(found), media_type="application/json", headers={"ETag": tag})


def _json(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


@router.post("/save", summary="Save a page the way the extension does")
def save(body: SaveIn, background: BackgroundTasks, account: Account, db: DbSession) -> dict[str, Any]:
    with once.held("extension-save", account.id, body.key) as found:
        made = found()
        if made is not None:
            entry, _list_row, _level = entries.reach(db, made, account.id)
            return {"state": "saved", "fallback": None, "entry": entries.detail(db, entry, account.id)}
        entry, info = extension.save(db, account.id, url=body.url, list_id=body.list_id,
                                     use_default=body.list_id is None, page_title=body.page_title,
                                     watchers=body.watchers, capture=body.capture)
        once.remember("extension-save", account.id, body.key, entry.id)
    if info["fetch"]:
        background.add_task(entries.fetch_now, entry.id)
    background.add_task(scheduler.wake)
    return {"state": info["state"], "fallback": info["fallback"], "entry": entries.detail(db, entry, account.id)}


#: The answers of "Alle Tabs speichern" by account and key, for a second click (MARK-25 EC-7).
_TABS_DONE: dict[tuple[int, str], dict[str, Any]] = {}


def _fetch_all(ids: list[int]) -> None:
    for entry_id in ids:
        entries.fetch_now(entry_id)


@router.post("/save-tabs", summary="Save every tab of the window into one list")
def save_tabs(body: TabsIn, background: BackgroundTasks, account: Account, db: DbSession) -> dict[str, Any]:
    with once.held("extension-tabs", account.id, body.key) as found:
        if found() is not None and (account.id, body.key) in _TABS_DONE:
            return _TABS_DONE[(account.id, body.key)]
        result = extension.save_tabs(db, account.id, body.list_id, [(tab.url, tab.title) for tab in body.tabs])
        fetch = result.pop("fetch")
        if body.key:
            if len(_TABS_DONE) > 200:
                _TABS_DONE.clear()
            _TABS_DONE[(account.id, body.key)] = result
            once.remember("extension-tabs", account.id, body.key, 1)
    if fetch:
        background.add_task(_fetch_all, fetch)
    background.add_task(scheduler.wake)
    return result


@router.post("/entries/{entry_id}/list", summary="Another list for the entry just saved")
def change_list(entry_id: int, body: ListIn, account: Account, db: DbSession) -> dict[str, Any]:
    moved = extension.relocate(db, account.id, entry_id, body.list_id)
    return entries.detail(db, moved, account.id)


def _reach_editable(entry_id: int, account_id: int) -> None:
    with SessionLocal() as db:
        entries.reach(db, entry_id, account_id, EDIT)


async def _capture_form(request: Request) -> tuple[bytes | None, bytes | None, dict[str, str]]:
    """The screenshot and the HTML of the form, each stopped at its limit before the body is whole (AC-8)."""
    most = from_browser.SHOT_MOST + from_browser.HTML_MOST + uploads.FORM_EXTRA
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > most:
        raise uploads.too_big(from_browser.SHOT_MOST + from_browser.HTML_MOST)
    counted = _Counted(request, most)
    reading = Request(request.scope, counted)
    try:
        form = await reading.form(max_files=2, max_fields=10, max_part_size=64 * 1024)
    except _TooBig:
        raise uploads.too_big(from_browser.SHOT_MOST + from_browser.HTML_MOST) from None
    except ClientDisconnect:
        raise error("upload_stopped", "The upload stopped before the file was whole.", 400) from None
    try:
        parts: dict[str, bytes | None] = {}
        for name, limit, too_big in (("shot", from_browser.SHOT_MOST, from_browser.shot_too_big),
                                     ("html", from_browser.HTML_MOST, from_browser.html_too_big)):
            file = form.get(name)
            if isinstance(file, UploadFile):
                data = await file.read(limit + 1)
                if len(data) > limit:
                    raise too_big()
                parts[name] = data or None
            else:
                parts[name] = None
        fields = {key: value for key, value in form.items() if isinstance(value, str)}
        return parts["shot"], parts["html"], fields
    finally:
        await form.close()


@router.post("/entries/{entry_id}/capture", summary="The page from the browser as a new version of the entry")
async def capture(entry_id: int, request: Request, background: BackgroundTasks, account: Account) -> dict[str, Any]:
    # MARK-32 EC-1: rights first, nobody without "Bearbeiten" gets to send 25 MB; another account's entry is 404.
    await run_in_threadpool(_reach_editable, entry_id, account.id)
    shot, html, fields = await _capture_form(request)
    key = fields.get("key", "")[:64]

    def save() -> dict[str, Any]:
        # The key holds for this entry only (review B9): the same key for another entry makes that entry's version.
        kind = f"extension-capture:{entry_id}"
        with SessionLocal() as db, once.held(kind, account.id, key) as found:
            entry, _list_row, _level = entries.reach(db, entry_id, account.id, EDIT)
            made = found()
            version = db.get(Version, made) if made is not None else None
            if version is None:
                version = from_browser.capture(db, account.id, entry, shot=shot, html=html, url=fields.get("url"),
                                               title=fields.get("title"))
                once.remember(kind, account.id, key, version.id)
            return {"version": {"id": version.id, "shot_bytes": version.shot_bytes, "html_bytes": version.html_bytes,
                                "final_url": version.final_url},
                    "entry": entries.detail(db, entry, account.id)}

    answer = await run_in_threadpool(save)
    background.add_task(scheduler.wake)
    return answer


@router.delete("/connection", status_code=204, summary="Trennen, from the extension")
def leave(request: Request, account: Account, db: DbSession) -> Response:
    row = _own_token(request)
    if row is None:
        raise error("connection_ended", "This browser was disconnected from nexmark.", 401)
    extension.disconnect(db, account.id, row.id)
    return Response(status_code=204)


@router.post("/connect", summary="Allow the extension that opened this tab (browser session only)")
def connect(body: ConnectIn, response: Response, _browser_only: Browser, account: Account,
            db: DbSession) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    return {"code": extension.make_code(db, account, body.code_challenge, body.name)}


@router.get("/connections", summary="Verbundene Browser (browser session only)")
def connections(_browser_only: Browser, account: Account, db: DbSession) -> dict[str, Any]:
    return {"connections": extension.connections(db, account.id)}


@router.delete("/connections/{token_id}", status_code=204, summary="Trennen, in nexmark (browser session only)")
def disconnect(token_id: int, _browser_only: Browser, account: Account, db: DbSession) -> Response:
    extension.disconnect(db, account.id, token_id)
    return Response(status_code=204)


@router.get("/prefs", summary="Tasten und Vorgaben: where a click saves, the bell (browser session only)")
def prefs(_browser_only: Browser, account: Account, db: DbSession) -> dict[str, Any]:
    stored = extension.prefs_of(db, account.id)
    writable = extension.writable_lists(db, account.id)
    return {**extension.prefs_shown(stored), **extension.capture_shown(stored, writable), "lists": writable}


@router.put("/prefs", summary="Change where a click saves and the bell (browser session only)")
def set_prefs(body: PrefsIn, _browser_only: Browser, account: Account, db: DbSession) -> dict[str, Any]:
    row = extension.set_prefs(db, account.id, target=body.target, bell=body.bell,
                              capture_always=body.capture_always, capture_lists=body.capture_lists)
    writable = extension.writable_lists(db, account.id)
    return {**extension.prefs_shown(row), **extension.capture_shown(row, writable), "lists": writable}
