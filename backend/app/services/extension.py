"""The browser extension (MARK-13): connecting a browser, what it needs to know, and saving the way it saves.

Connecting happens in a browser tab, never in the extension's popup: the extension opens ``/extension/connect`` with a
PKCE challenge, the account signs in there as always and allows it; the page gets a code (good once, five minutes)
and goes to ``/extension/connected?code=…``, where the extension reads the code from the tab's address and trades it
with its verifier for a key ``nmk_…`` (``redeem``). The key is a row of ``api_tokens`` (kind ``extension``),
independent of any browser session; "Trennen" (in the popup or in nexmark) deletes it.

The extension learns which pages are saved from ``saved_index``: every address key (``urls.key``) of the entries the
account sees. It compares the pages the browser visits with that list itself; a visited address never reaches the
server, only what the account saves.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
import secrets
from datetime import timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import __version__
from ..errors import error
from ..models import Account, ApiToken, utcnow
from ..models_entries import TITLE_MAX, Entry
from ..models_extension import RECENT_MOST, TARGET_ASK, TARGET_LAST, ExtensionCode, ExtensionPrefs
from ..models_lists import EDIT, OWNER, READ, BookmarkList
from ..models_talk import EntryComment, EntryVote
from ..security import account_out
from . import apitokens, entries, from_browser, lists, urls, watch_spec

logger = logging.getLogger("nexmark.extension")

#: The version of the extension's interface. The extension knows the oldest server interface it can work with, the
#: server the oldest extension interface it still serves (MARK-13 EC-14): either side says clearly which one is too old.
API = 1
MIN_EXTENSION_API = 1
#: How long a code of the connect page is good.
CODE_MINUTES = 5
#: Wrong verifiers before a code is gone.
CODE_TRIES = 3
NAME_MAX = 100
#: How long after saving the popup's "Gespeichert in <Liste ▾>" still takes an entry out of somebody else's list.
JUST_SAVED = timedelta(minutes=10)
_CHALLENGE = re.compile(r"^[A-Za-z0-9_-]{43,128}$")
_VERIFIER = re.compile(r"^[A-Za-z0-9._~-]{43,128}$")


def hello() -> dict[str, Any]:
    """What tells the extension that nexmark answers at an address, and in which version (EC-13, EC-14)."""
    return {"app": "nexmark", "version": __version__, "api": API, "min_extension_api": MIN_EXTENSION_API}


# --- Preferences ----------------------------------------------------------------------------------------------------


def prefs_of(db: Session, account_id: int) -> ExtensionPrefs:
    """The account's choices; the factory values while it chose nothing (not stored until then)."""
    found = db.get(ExtensionPrefs, account_id)
    if found is not None:
        return found
    return ExtensionPrefs(account_id=account_id, target=TARGET_LAST, bell=True, recent=[])


def _stored_prefs(db: Session, account_id: int) -> ExtensionPrefs:
    found = db.get(ExtensionPrefs, account_id)
    if found is None:
        found = ExtensionPrefs(account_id=account_id, target=TARGET_LAST, bell=True, recent=[])
        db.add(found)
    return found


def _target_value(raw: Any) -> str:
    if raw in (TARGET_LAST, TARGET_ASK):
        return str(raw)
    if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
        return str(raw)
    if isinstance(raw, str) and raw.isdigit():
        return raw
    raise error("invalid_input", "This choice is not known.", 422, fields=["target"])


def _capture_ids(db: Session, account_id: int, raw: Any) -> list[int]:
    """MARK-32 AC-3: the lists of "Außerdem in diesen Listen"; only lists the account may save into."""
    if not isinstance(raw, list) or len(raw) > 2000:
        raise error("invalid_input", "This choice is not known.", 422, fields=["capture_lists"])
    wanted = []
    for each in raw:
        if not isinstance(each, int) or isinstance(each, bool):
            raise error("invalid_input", "This choice is not known.", 422, fields=["capture_lists"])
        if each not in wanted:
            wanted.append(each)
    allowed = set(lists.visible_ids(db, account_id, editable=True))
    # Review B4: a list chosen before that the account may no longer save into (the share was taken back, the list
    # went) drops out silently; the page shows it no more and sends it back unknowingly with the next change.
    stored = set(prefs_of(db, account_id).capture_lists or [])
    wanted = [each for each in wanted if each in allowed or each not in stored]
    if any(each not in allowed for each in wanted):
        raise error("read_only", "You can only read this list.", 403, fields=["capture_lists"])
    return wanted


def set_prefs(db: Session, account_id: int, *, target: Any = None, bell: Any = None, capture_always: Any = None,
              capture_lists: Any = None) -> ExtensionPrefs:
    """ "Klick aufs Symbol speichert in" and "Glocke im Symbol zeigen" (AC-17), and when the page goes along from
    the browser (MARK-32 AC-3). A chosen list must be one the account may write into (AC-13)."""
    prefs = _stored_prefs(db, account_id)
    if capture_always is not None:
        prefs.capture_always = bool(capture_always)
    if capture_lists is not None:
        prefs.capture_lists = _capture_ids(db, account_id, capture_lists)
    if target is not None:
        value = _target_value(target)
        if value.isdigit() and int(value) not in set(lists.visible_ids(db, account_id, editable=True)):
            raise error("read_only", "You can only read this list.", 403, fields=["target"])
        prefs.target = value
    if bell is not None:
        prefs.bell = bool(bell)
    prefs.updated_at = utcnow()
    db.commit()
    return prefs


def _remember_list(db: Session, account_id: int, list_id: int) -> None:
    """The list goes first in "Zuletzt benutzt" (AC-3, AC-17); the inbox counts like any list."""
    prefs = _stored_prefs(db, account_id)
    recent = [int(each) for each in (prefs.recent or []) if isinstance(each, int) and each != list_id]
    prefs.recent = [list_id, *recent][:RECENT_MOST]
    prefs.updated_at = utcnow()


#: The same for the bookmarklet and the phone's share menu (MARK-14): one "Zuletzt benutzt" for every way of saving.
remember_list = _remember_list


def prefs_shown(prefs: ExtensionPrefs) -> dict[str, Any]:
    target: Any = prefs.target
    if isinstance(target, str) and target.isdigit():
        target = int(target)
    return {"target": target, "bell": bool(prefs.bell)}


def capture_shown(prefs: ExtensionPrefs, writable: list[dict[str, Any]]) -> dict[str, Any]:
    """MARK-32 AC-3: "Beim Speichern immer mitschicken" and the lists with their own check, only those the account
    may still save into (``writable``, review B4)."""
    ids = {row["id"] for row in writable}
    return {"capture_always": bool(prefs.capture_always),
            "capture_lists": [each for each in (prefs.capture_lists or []) if isinstance(each, int) and each in ids]}


def captures_into(prefs: ExtensionPrefs, row: dict[str, Any]) -> bool:
    """MARK-32 AC-3: whether saving into the list sends the page from the browser along by itself: "immer" only for
    an own list nobody else has and without a guest link, any list with its own check."""
    if row["id"] in (prefs.capture_lists or []):
        return True
    return bool(prefs.capture_always) and row.get("owner") is None and not row.get("shared")


# --- Lists ------------------------------------------------------------------------------------------------------------


def writable_lists(db: Session, account_id: int) -> list[dict[str, Any]]:
    """The lists the extension offers, in the sidebar's order: the inbox first, the own ones, then the shared ones the
    account may edit, with their owner ("von <Name>"); never one it may only read (AC-13)."""
    listing = lists.listing(db, account_id)
    out = []
    for row in [*listing["own"], *listing["shared"]]:
        if row["level"] == READ:
            continue
        owner = row.get("owner") if row["level"] != OWNER else None
        out.append({"id": row["id"], "name": row["name"], "inbox": row["inbox"], "color": row["color"],
                    "symbol": row["symbol"], "owner": owner["name"] if owner else None,
                    "watch_defaults": row["watch_defaults"], "path": row.get("path") or [],
                    # MARK-32 EC-7: others see what is sent from the browser into it (shared or a guest link).
                    "shared": bool(row.get("shared") or row.get("guest_link"))})
    return out


def recent_ids(prefs: ExtensionPrefs, writable: list[dict[str, Any]]) -> list[int]:
    """The lists of "Zuletzt benutzt" that are still writable; the inbox while none was used yet (AC-19)."""
    ids = {row["id"] for row in writable}
    recent = [each for each in (prefs.recent or []) if each in ids]
    if not recent:
        inbox = next((row["id"] for row in writable if row["inbox"]), None)
        recent = [inbox] if inbox is not None else []
    return recent


def default_list(prefs: ExtensionPrefs, writable: list[dict[str, Any]]) -> tuple[int | None, dict[str, Any] | None]:
    """Where a click on the symbol saves (AC-17): the last used list, a chosen one or None for "Immer fragen". A chosen
    list that is no longer writable falls back to the inbox, with its number for the sentence of EC-7."""
    inbox = next((row["id"] for row in writable if row["inbox"]), None)
    if prefs.target == TARGET_ASK:
        return None, None
    if prefs.target == TARGET_LAST:
        recent = recent_ids(prefs, writable)
        return (recent[0] if recent else inbox), None
    wanted = int(prefs.target) if str(prefs.target).isdigit() else None
    if wanted is not None and any(row["id"] == wanted for row in writable):
        return wanted, None
    return inbox, {"list_id": wanted}


# --- What the extension needs ------------------------------------------------------------------------------------


def state(db: Session, account: Account, token: ApiToken | None) -> dict[str, Any]:
    """Account, connection, choices, lists and the beats of this server, for the popup and the menus (AC-8, AC-17,
    EC-17)."""
    prefs = prefs_of(db, account.id)
    writable = [{**row, "capture": captures_into(prefs, row)} for row in writable_lists(db, account.id)]
    target, _fallback = default_list(prefs, writable)
    return {
        **hello(),
        "account": {"id": account.id, "name": account.name, "display_name": account.display_name or account.name},
        "connection": connection_shown(token) if token is not None else None,
        "prefs": prefs_shown(prefs),
        "default_list": target,
        "lists": writable,
        "recent": recent_ids(prefs, writable),
        "allowed_every": watch_spec.allowed_every(db),
        # MARK-32 EC-11: this server takes the page from the browser, with its limits (AC-8).
        "capture": {"html_most": from_browser.HTML_MOST, "shot_most": from_browser.SHOT_MOST,
                    **capture_shown(prefs, writable)},
    }


def _changed_ids(db: Session, account_id: int) -> set[int]:
    selects = [hook(db, account_id) for hook in entries.CHANGED]
    if not selects:
        return set()
    query = selects[0] if len(selects) == 1 else selects[0].union(*selects[1:])
    return set(db.scalars(query))


def saved_index(db: Session, account_id: int) -> dict[str, Any]:
    """Every saved address the account sees, as ``[key, entry, list, changed]`` (AC-14, EC-10, EC-11), with a tag
    over it so that an unchanged index costs nothing to ask for again."""
    ids = lists.visible_ids(db, account_id)
    rows = db.execute(select(Entry.url_key, Entry.id, Entry.list_id).where(
        Entry.list_id.in_(ids), Entry.deleted_at.is_(None), Entry.url_key != "")
        .order_by(Entry.id)).all() if ids else []
    changed = _changed_ids(db, account_id) if rows else set()
    items = [[key, entry_id, list_id, 1 if entry_id in changed else 0] for key, entry_id, list_id in rows]
    digest = hashlib.sha256(repr(items).encode("utf-8")).hexdigest()[:32]
    return {"tag": digest, "items": items}


# --- Saving -----------------------------------------------------------------------------------------------------


def _list_name(db: Session, list_id: int | None) -> dict[str, Any] | None:
    if list_id is None:
        return None
    row = db.get(BookmarkList, list_id)
    return {"list_id": list_id, "name": row.name if row is not None else "", "inbox": bool(row and row.inbox)}


def save(db: Session, account_id: int, *, url: Any, list_id: int | None, use_default: bool, page_title: Any,
         watchers: Any = None, capture: bool = False) -> tuple[Entry, dict[str, Any]]:
    """Saves the way the extension does: into the list asked for, or the default (AC-2, AC-17); a list that is no
    longer writable puts the page into the inbox and says so (EC-7); a page already in the list gives that entry,
    nothing twice (EC-5, EC-9). Answers the entry and ``{state, fallback, fetch}``."""
    writable = writable_lists(db, account_id)
    ids = {row["id"] for row in writable}
    inbox = next((row["id"] for row in writable if row["inbox"]), None)
    fallback = None
    if list_id is None and use_default:
        prefs = prefs_of(db, account_id)
        list_id, missing = default_list(prefs, writable)
        if missing is not None:
            fallback = _list_name(db, missing["list_id"])
        if list_id is None:
            # "Immer fragen" without a choice: the inbox, never a guess.
            list_id = inbox
    elif list_id is not None and list_id not in ids:
        fallback = _list_name(db, list_id)
        list_id = inbox
    if list_id is None:
        list_id = lists.ensure_inbox(db, account_id).id
    key = urls.key(urls.clean(url))
    found = entries.duplicate_in(db, list_id, key)
    if found is not None:
        _remember_list(db, account_id, list_id)
        db.commit()
        return found, {"state": "already", "fallback": fallback, "fetch": False}
    entry, fetch = entries.create(db, account_id, url=url, list_id=list_id, watchers=watchers)
    title = " ".join(str(page_title or "").split())[:TITLE_MAX]
    if title and not entry.page_title:
        # The title the browser shows, until nexmark's own fetch brings the page's.
        entry.page_title = title
        entries.reindex(entry)
    if capture:
        # MARK-32 AC-11: the page from the browser follows and will be the first version.
        from_browser.wait_first(db, entry)
    _remember_list(db, account_id, list_id)
    db.commit()
    return entry, {"state": "saved", "fallback": fallback, "fetch": fetch}


#: MARK-25 EC-3: the most tabs saved at once.
TABS_MOST = 100


def save_tabs(db: Session, account_id: int, list_id: int, tabs: list[tuple[str, str]]) -> dict[str, Any]:
    """"Alle Tabs speichern" (MARK-25 AC-3): every page into the one list, with the tab's title and the list's
    watchers; one already in the list counts as there, one that cannot be saved names its reason. A list that is gone
    or only to be read saves nothing (EC-4). Home-network addresses become bookmarks as always (EC-5). Answers
    ``{saved, already, failed, list, fetch}`` (``fetch``: the new entries whose page still has to be fetched)."""
    try:
        row, _level = lists.reach(db, list_id, account_id, EDIT)
    except HTTPException as problem:
        detail = problem.detail if isinstance(problem.detail, dict) else {}
        if detail.get("code") == "not_found":
            raise lists.gone() from None
        raise
    saved = already = 0
    failed: list[dict[str, str]] = []
    fetch: list[int] = []
    seen: set[str] = set()
    for url, title in tabs[:TABS_MOST]:
        try:
            key = urls.key(urls.clean(url))
        except HTTPException as problem:
            failed.append({"url": str(url)[:2048], "title": str(title)[:200], "reason": _code(problem)})
            continue
        if key in seen:
            continue
        seen.add(key)
        if entries.duplicate_in(db, row.id, key) is not None:
            already += 1
            continue
        try:
            entry, needs = entries.create(db, account_id, url=url, list_id=row.id)
        except HTTPException as problem:
            db.rollback()
            failed.append({"url": str(url)[:2048], "title": str(title)[:200], "reason": _code(problem)})
            continue
        clean = " ".join(str(title or "").split())[:TITLE_MAX]
        if clean and not entry.page_title:
            entry.page_title = clean
            entries.reindex(entry)
        saved += 1
        if needs:
            fetch.append(entry.id)
    _remember_list(db, account_id, row.id)
    db.commit()
    return {"saved": saved, "already": already, "failed": failed,
            "list": {"id": row.id, "name": row.name, "inbox": row.inbox}, "fetch": fetch}


def _code(problem: HTTPException) -> str:
    detail = problem.detail if isinstance(problem.detail, dict) else {}
    return str(detail.get("code") or "invalid")


def _just_saved(db: Session, entry: Entry, account_id: int) -> bool:
    """The entry the person itself saved a moment ago, nobody has voted on or commented yet."""
    if entry.added_by != account_id or entry.created_at is None or utcnow() - entry.created_at > JUST_SAVED:
        return False
    talked = db.scalar(select(EntryVote.id).where(EntryVote.entry_id == entry.id).limit(1)) is not None
    return not talked and db.scalar(select(EntryComment.id).where(EntryComment.entry_id == entry.id).limit(1)) is None


def relocate(db: Session, account_id: int, entry_id: int, list_id: int) -> Entry:
    """ "Gespeichert in <Liste ▾>": another list for the entry just saved (AC-2). Out of an own list it moves; out of a
    shared list the account may edit, only the entry it saved a moment ago changes its list (a copy in the new list,
    the old one into the trash): anything older, or with votes and comments of others, stays where it is (D1: only
    the owner moves out of a list)."""
    entry, source, _level = entries.reach(db, entry_id, account_id, EDIT)
    if source.owner_id == account_id:
        entries.move(db, entry, source, list_id, account_id)
        moved = entry
    else:
        if not _just_saved(db, entry, account_id):
            raise error("owner_only", "Only the owner of the list may do this.", 403)
        moved = entries.copy(db, entry, list_id, account_id, own_only=False)
        entries.trash(db, entry, account_id)
    _remember_list(db, account_id, moved.list_id)
    db.commit()
    return moved


# --- Connecting --------------------------------------------------------------------------------------------------


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _s256(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")


def _clean_name(raw: Any) -> str:
    text = " ".join(str(raw or "").split())[:NAME_MAX]
    return text or "Browser"


def _sweep_codes(db: Session) -> None:
    db.execute(delete(ExtensionCode).where(ExtensionCode.expires_at <= utcnow()))


def make_code(db: Session, account: Account, challenge: Any, name: Any) -> str:
    """The account allowed the extension in the tab (AC-1): a code for the address of the page that follows."""
    if not isinstance(challenge, str) or not _CHALLENGE.match(challenge):
        raise error("invalid_input", "The request of the extension is not valid.", 422, fields=["code_challenge"])
    _sweep_codes(db)
    code = secrets.token_urlsafe(32)
    db.add(ExtensionCode(code_hash=_digest(code), account_id=account.id, challenge=challenge,
                         name=_clean_name(name), expires_at=utcnow() + timedelta(minutes=CODE_MINUTES)))
    db.commit()
    logger.info("Extension allowed account=%s", account.name)
    return code


def redeem(db: Session, code: Any, verifier: Any) -> tuple[Account, ApiToken, str]:
    """The extension trades the code and its verifier for its key. Unknown, run out, used and wrong answer alike."""
    refused = error("code_invalid", "This code is not valid (any more). Connect again.", 400)
    if not isinstance(code, str) or not isinstance(verifier, str) or not code or len(code) > 200 \
            or not _VERIFIER.match(verifier):
        raise refused
    _sweep_codes(db)
    row = db.get(ExtensionCode, _digest(code))
    if row is None:
        db.commit()
        raise refused
    if not hmac.compare_digest(_s256(verifier), row.challenge):
        row.tries += 1
        if row.tries >= CODE_TRIES:
            db.delete(row)
        db.commit()
        raise refused
    account = db.get(Account, row.account_id)
    name = row.name
    db.delete(row)
    if account_out(account):
        db.commit()
        raise refused
    made, secret = apitokens.make(db, account, name, kind=apitokens.TOKEN_EXTENSION, commit=False)
    db.commit()
    logger.info("Extension connected account=%s connection=%s", account.name, made.id)
    return account, made, secret


def connection_shown(row: ApiToken) -> dict[str, Any]:
    return {"id": row.id, "name": row.name, "created_at": row.created_at.isoformat(),
            "last_used_at": row.last_used_at.isoformat() if row.last_used_at else None}


def connections(db: Session, account_id: int) -> list[dict[str, Any]]:
    """ "Verbundene Browser" (AC-16), the newest first."""
    rows = db.scalars(select(ApiToken).where(ApiToken.account_id == account_id,
                                             ApiToken.kind == apitokens.TOKEN_EXTENSION)
                      .order_by(ApiToken.created_at.desc(), ApiToken.id.desc()))
    return [connection_shown(row) for row in rows]


def disconnect(db: Session, account_id: int, token_id: int) -> None:
    """ "Trennen" (AC-9): the key is gone at once; the extension hears ``connection_ended`` next time."""
    row = db.get(ApiToken, token_id)
    if row is None or row.account_id != account_id or row.kind != apitokens.TOKEN_EXTENSION:
        raise error("not_found", "Not found.", 404)
    db.delete(row)
    db.commit()
    logger.info("Extension disconnected token_id=%s", token_id)
