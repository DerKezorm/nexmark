"""Sharing a list with other accounts of the server (MARK-10) and its link for guests (MARK-12), over the shared module
teilen (``vendor/nexteilen``).

- **The thing** is a list (kind ``list``) with its owner; the levels are the module's ``read`` ("Lesen") and ``edit``
  ("Bearbeiten"). Only the owner shares (no level of a share may). What a level allows is nexmark's own
  (``lists.reach``, ``entries.reach``): "Lesen" may vote and comment too (D10). ``list_shares`` holds who has it.
- **The inbox** of an account is no list to share (``Thing.levels`` empty, no link for guests).
- **No accepting:** a share counts the moment it is saved; the list stands in the person's "Mit mir geteilt".
- **The mail** goes to a new person only when the owner left "Neuen Personen eine Mail schicken" on in the dialog (the
  page sends ``X-Nexmark-Share-Mail: off`` otherwise) and the person's own switch "Wenn jemand etwas mit dir teilt"
  (My account › Notifications, ``notify.prefs(...)["shared"]``) is on. Without a mail server the share holds.
- **A list in the trash, or whose owner is deleted,** is no thing; a blocked owner's lists stay shared, only their
  links for guests rest (the module's ``guest.find``).
- **The link for guests** (MARK-12) is the module's, kept in ``list_guest_links`` with its password and the switch
  ``show_notes``. Its address starts with the address for guests (``guest_url``) where the operator set one; the mail
  of a share keeps the normal address (``base_url``).
- **The link for guests of one entry** (MARK-31) is the module's too, of the kind ``entry``: only the owner of the
  entry's list makes it, with a password and the switches ``show_notes`` and ``show_archive``; nobody shares an entry
  with accounts (``set_share`` refuses). Kept in ``entry_guest_links`` with the owner it was made by: once another
  account owns the entry the link has ended (EC-3). The entry or its list in the trash, or the owner blocked, rests it
  (EC-2); back again, it holds again.
- **Deleting an account** hands its shared lists over to a person with access, as the dialog chose (module
  ``handover``, D17; ``hand_over_for``); without a choice they go into the trash and their links end.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Iterator, Mapping
from datetime import datetime, tzinfo
from typing import Any

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Account, utcnow
from ..models_entries import Entry
from ..models_lists import EDIT, READ, BookmarkList, EntryGuestLink, ListGuestLink, ListShare
from ..security import account_out, decrypt_secret, encrypt_secret
from ..vendor import nexpost, nexteilen
from . import changes, entries, lists, notify, settings_service

logger = logging.getLogger("nexmark.sharing")

KIND = "list"
#: MARK-31: one entry's link for guests.
ENTRY_KIND = "entry"
#: Where the button of the mail leads: the list's page.
LINK = "/lists/{id}"
#: The header with which the page says that the owner switched "Neuen Personen eine Mail schicken" off (AC-1, AC-6).
MAIL_HEADER = "X-Nexmark-Share-Mail"
_SEAL = "guest-link"


def configure() -> None:
    nexteilen.configure(nexteilen.AppConfig(
        app_name="nexmark",
        kinds=(nexteilen.Kind(
            KIND,
            levels=(nexteilen.READ, nexteilen.EDIT),
            guest=True,
            guest_password=True,
            guest_options=(nexteilen.Option("show_notes", {"de": "Notizen zeigen", "en": "Show notes"}),),
            phrase={"de": "die Liste „{name}“", "en": "the list “{name}”"},
        ), nexteilen.Kind(
            ENTRY_KIND,
            # The module wants a level; nobody gets one: ``set_share`` refuses every share of an entry (MARK-31).
            levels=(nexteilen.READ,),
            guest=True,
            guest_password=True,
            guest_options=(nexteilen.Option("show_notes", {"de": "Notiz zeigen", "en": "Show note"}),
                           nexteilen.Option("show_archive", {"de": "Archivkopie zeigen", "en": "Show archive copy"})),
            phrase={"de": "den Eintrag „{name}“", "en": "the entry “{name}”"},
        )),
        guest_path=lambda kind, token: f"/g/{token}",
    ))


def _id(value: Any) -> int | None:
    text = str(value)
    return int(text) if text.isascii() and text.isdigit() and len(text) <= 18 else None


def guest_base(db: Session, fallback: str = "") -> str:
    """Where links for guests start: the address for guests (MARK-12), else the normal one."""
    own = str(settings_service.get(db, "guest_url") or "").strip().rstrip("/")
    return own or settings_service.public_url(db) or fallback


class TeilenStore:
    """``nexteilen.Store`` (with ``owned`` and ``set_owner``) inside one session. ``mail`` false: the owner switched
    the mail to new people off in the dialog."""

    def __init__(self, db: Session, *, base: str = "", guests: str = "", mail: bool = True) -> None:
        self.db = db
        self.base = base.rstrip("/")
        self.guests = (guests or base).rstrip("/")
        self.mail = mail
        self._post: Any = None

    # --- Things and shares --------------------------------------------------------------------------------------

    def _list(self, kind: str, thing_id: Any) -> BookmarkList | None:
        found = _id(thing_id) if kind == KIND else None
        row = self.db.get(BookmarkList, found) if found is not None else None
        if row is None or row.deleted_at is not None:
            return None
        owner = self.db.get(Account, row.owner_id)
        if owner is None or owner.deleted_at is not None:
            return None
        return row

    def _thing(self, row: BookmarkList) -> nexteilen.Thing:
        if row.inbox:
            return nexteilen.Thing(kind=KIND, id=row.id, name=row.name, owner=row.owner_id, levels=(), guest=False,
                                   link=LINK.format(id=row.id))
        return nexteilen.Thing(kind=KIND, id=row.id, name=row.name, owner=row.owner_id, link=LINK.format(id=row.id))

    def entry(self, thing_id: Any) -> tuple[Entry, BookmarkList] | None:
        """An entry that may have a link for guests now: neither it nor its list in the trash, its owner there."""
        found = _id(thing_id)
        entry = self.db.get(Entry, found) if found is not None else None
        if entry is None or entry.deleted_at is not None:
            return None
        row = self._list(KIND, entry.list_id)
        return (entry, row) if row is not None else None

    def thing(self, kind: str, thing_id: Any) -> nexteilen.Thing | None:
        if kind == ENTRY_KIND:
            found = self.entry(thing_id)
            if found is None:
                return None
            entry, row = found
            return nexteilen.Thing(kind=ENTRY_KIND, id=entry.id, name=entries.shown_title(entry), owner=row.owner_id,
                                   link=f"/entries/{entry.id}")
        row = self._list(kind, thing_id)
        return self._thing(row) if row is not None else None

    def shares(self, kind: str, thing_id: Any) -> list[nexteilen.Share]:
        found = _id(thing_id) if kind == KIND else None
        if found is None:
            return []
        rows = self.db.scalars(select(ListShare).join(Account, Account.id == ListShare.account_id)
                               .where(ListShare.list_id == found, Account.deleted_at.is_(None))
                               .order_by(ListShare.created_at, ListShare.id))
        return [nexteilen.Share(account=row.account_id, level=row.level, since=row.created_at) for row in rows
                if row.level in (READ, EDIT)]

    def set_share(self, kind: str, thing_id: Any, account: Any, level: str, change: nexteilen.Change) -> None:
        if kind == ENTRY_KIND:
            # MARK-31 out of scope: an entry is shared with accounts through its list (MARK-10).
            raise nexteilen.ShareError("share_not_shareable", "This cannot be shared.")
        row_list = self._list(kind, thing_id)
        person = _id(account)
        if row_list is None or person is None:
            return
        row = self.db.scalar(select(ListShare).where(ListShare.list_id == row_list.id,
                                                     ListShare.account_id == person))
        if row is None:
            self.db.add(ListShare(list_id=row_list.id, account_id=person, level=level))
        else:
            # "Lesen" counts at once (EC-5); what the person added and the watchers it set stay.
            row.level = level
        self.db.flush()
        logger.info("List shared id=%s with=%s level=%s", row_list.id, person, level)

    def remove_share(self, kind: str, thing_id: Any, account: Any, change: nexteilen.Change) -> None:
        list_id = _id(thing_id) if kind == KIND else None
        person = _id(account)
        if list_id is None or person is None:
            return
        row = self.db.scalar(select(ListShare).where(ListShare.list_id == list_id, ListShare.account_id == person))
        if row is not None:
            # Its entries, votes and comments stay in the list (AC-5, AC-7).
            self.db.delete(row)
            self.db.flush()
            logger.info("List share ended id=%s with=%s left=%s", list_id, person, change.left)

    # --- Handing over (D17) -------------------------------------------------------------------------------------

    def owned(self, account: Any) -> list[nexteilen.Thing]:
        found = _id(account)
        if found is None:
            return []
        rows = self.db.scalars(select(BookmarkList).where(BookmarkList.owner_id == found,
                                                          BookmarkList.deleted_at.is_(None),
                                                          BookmarkList.inbox.is_(False)).order_by(BookmarkList.id))
        return [self._thing(row) for row in rows]

    def set_owner(self, kind: str, thing_id: Any, account: Any, change: nexteilen.Change) -> None:
        list_id = _id(thing_id) if kind == KIND else None
        person = _id(account)
        row = self.db.get(BookmarkList, list_id) if list_id is not None else None
        if row is None or person is None:
            return
        held = self.db.scalar(select(ListShare).where(ListShare.list_id == row.id, ListShare.account_id == person))
        if held is not None:
            self.db.delete(held)
        row.owner_id = person
        row.updated_at = utcnow()
        # The tree stays with each owner (MARK-22 EC-6, B396).
        lists.detach(self.db, row)
        self.db.flush()
        logger.info("List handed over id=%s to=%s", row.id, person)

    # --- People -------------------------------------------------------------------------------------------------

    @staticmethod
    def _person(row: Account) -> nexteilen.Person:
        gone = account_out(row)
        picture = ""
        if row.avatar_at is not None and not gone:
            picture = f"/api/avatars/{row.id}?v={int(row.avatar_at.timestamp())}"
        return nexteilen.Person(id=row.id, name=row.display_name or row.name, picture=picture, blocked=gone)

    def people(self) -> list[nexteilen.Person]:
        return [self._person(row) for row in self.db.scalars(select(Account).where(Account.deleted_at.is_(None)))]

    def person(self, account: Any) -> nexteilen.Person | None:
        found = _id(account)
        row = self.db.get(Account, found) if found is not None else None
        return self._person(row) if row is not None and row.deleted_at is None else None

    def person_by_address(self, address: str) -> nexteilen.Person | None:
        rows = self.db.scalars(select(Account).where(func.lower(Account.email) == address.strip().lower(),
                                                     Account.deleted_at.is_(None))).all()
        return self._person(rows[0]) if len(rows) == 1 else None

    # --- The link for guests (MARK-12) --------------------------------------------------------------------------

    def _link_row(self, kind: str, thing_id: Any) -> ListGuestLink | EntryGuestLink | None:
        found = _id(thing_id)
        if found is None:
            return None
        if kind == ENTRY_KIND:
            return self.db.scalar(select(EntryGuestLink).where(EntryGuestLink.entry_id == found))
        if kind != KIND:
            return None
        return self.db.scalar(select(ListGuestLink).where(ListGuestLink.list_id == found))

    def _owner_now(self, row: EntryGuestLink) -> bool:
        """Whether the entry's list still has the owner the link was made by (MARK-31 EC-3)."""
        entry = self.db.get(Entry, row.entry_id)
        owner = self.db.scalar(select(BookmarkList.owner_id).where(BookmarkList.id == entry.list_id)) if entry else None
        return owner == row.owner_id

    @staticmethod
    def _link(row: ListGuestLink | EntryGuestLink) -> nexteilen.GuestLink:
        options = row.options if isinstance(row.options, dict) else {}
        return nexteilen.GuestLink(token_hash=row.token_hash, sealed=row.sealed, since=row.since,
                                   expires_at=row.expires_at, expires_on=row.expires_on or "", by=row.by_id,
                                   password_hash=row.password_hash or "",
                                   options={key: bool(value) for key, value in options.items()})

    def guest_link(self, kind: str, thing_id: Any) -> nexteilen.GuestLink | None:
        row = self._link_row(kind, thing_id)
        if isinstance(row, EntryGuestLink) and not self._owner_now(row):
            return None
        return self._link(row) if row is not None else None

    def save_guest_link(self, kind: str, thing_id: Any, link: nexteilen.GuestLink) -> None:
        if kind == ENTRY_KIND:
            self._save_entry_link(thing_id, link)
            return
        list_id = _id(thing_id) if kind == KIND else None
        if list_id is None:
            return
        row = self._link_row(kind, list_id)
        if row is None:
            row = ListGuestLink(list_id=list_id, since=link.since or utcnow(),
                                by_id=_id(link.by) if link.by is not None else None)
            self.db.add(row)
        row.token_hash, row.sealed = link.token_hash, link.sealed
        row.expires_at, row.expires_on = link.expires_at, link.expires_on or ""
        row.password_hash = link.password_hash or ""
        row.options = dict(link.options)
        self.db.flush()

    def _save_entry_link(self, thing_id: Any, link: nexteilen.GuestLink) -> None:
        found = self.entry(thing_id)
        if found is None:
            return
        entry, row_list = found
        row = self.db.scalar(select(EntryGuestLink).where(EntryGuestLink.entry_id == entry.id))
        if row is not None and row.owner_id != row_list.owner_id:
            # The link of the owner before has ended (EC-3); the new owner's starts afresh.
            self.db.delete(row)
            self.db.flush()
            row = None
        if row is None:
            row = EntryGuestLink(entry_id=entry.id, owner_id=row_list.owner_id, since=link.since or utcnow(),
                                 by_id=_id(link.by) if link.by is not None else None)
            self.db.add(row)
        row.token_hash, row.sealed = link.token_hash, link.sealed
        row.expires_at, row.expires_on = link.expires_at, link.expires_on or ""
        row.password_hash = link.password_hash or ""
        row.options = dict(link.options)
        self.db.flush()

    def remove_guest_link(self, kind: str, thing_id: Any) -> None:
        row = self._link_row(kind, thing_id)
        if row is not None:
            self.db.delete(row)
            self.db.flush()

    def guest_link_by_hash(self, token_hash: str) -> tuple[str, Any, nexteilen.GuestLink] | None:
        row = self.db.scalar(select(ListGuestLink).where(ListGuestLink.token_hash == token_hash))
        if row is not None:
            return KIND, row.list_id, self._link(row)
        own = self.db.scalar(select(EntryGuestLink).where(EntryGuestLink.token_hash == token_hash))
        if own is None or not self._owner_now(own):
            return None
        return ENTRY_KIND, own.entry_id, self._link(own)

    def guest_links_allowed(self) -> bool:
        return bool(settings_service.get(self.db, "guest_links"))

    def seal(self, text: str) -> str:
        return encrypt_secret(text, _SEAL)

    def unseal(self, sealed: str) -> str:
        try:
            return decrypt_secret(sealed, _SEAL) if sealed else ""
        except Exception:  # noqa: BLE001 - sealed with another server's key (a backup of another server)
            return ""

    def time_zone(self, account: Any) -> tzinfo:
        found = _id(account)
        return changes.zone_of(self.db.get(Account, found) if found is not None else None)

    def base_url(self) -> str:
        # The module asks the same question for the address of the link for guests and for the button of the mail;
        # only the link starts with the address for guests (a wish to the module: ``guest_base_url``).
        caller = str(sys._getframe(1).f_globals.get("__name__", ""))
        return self.guests if caller.endswith("nexteilen.guest") else self.base

    # --- Mail ---------------------------------------------------------------------------------------------------

    def share_mail(self, account: Any) -> bool:
        if not self.mail:
            return False
        found = _id(account)
        row = self.db.get(Account, found) if found is not None else None
        return row is None or bool(notify.prefs(row).get("shared", True))

    def _post_store(self) -> Any:
        from .post_store import PostStore

        self._post = self._post or PostStore(self.db)
        return self._post

    def notify(self, account: Any) -> Any:
        found = _id(account)
        row = self.db.get(Account, found) if found is not None else None
        if account_out(row):
            return None
        return nexpost.app_letters.recipient(self._post_store(), account)

    def send(self, letter: Any) -> None:
        nexpost.outbox.queue(self._post_store(), letter)

    def commit(self) -> None:
        self.db.commit()


def base_of(request: Request, db: Session) -> str:
    return settings_service.public_url(db) or str(request.base_url).rstrip("/")


def request_store(request: Request) -> Iterator[TeilenStore]:
    """The dependency of the module's routes: a store over a session of its own, with the server's addresses and the
    dialog's choice of the mail."""
    from ..db import SessionLocal

    mail = request.headers.get(MAIL_HEADER, "").strip().lower() != "off"
    with SessionLocal() as db:
        base = base_of(request, db)
        yield TeilenStore(db, base=base, guests=guest_base(db, base), mail=mail)


def viewer_of(account: Any) -> nexteilen.Viewer:
    return nexteilen.Viewer(id=account.id, operator=account.role == "operator", language=account.language or "")


# --- What else the dialog and the lists show ------------------------------------------------------------------------


def people_extra(db: Session, list_id: int) -> list[dict[str, Any]]:
    """Per person with access: since when and how many entries it added (the line "seit … · hat N Einträge
    hinzugefügt", AC-1), in the order of the dialog."""
    # The same people in the same order as the dialog's rows (no deleted or blocked accounts).
    shares = db.execute(select(ListShare.account_id, ListShare.created_at)
                        .join(Account, Account.id == ListShare.account_id)
                        .where(ListShare.list_id == list_id, Account.deleted_at.is_(None),
                               Account.blocked_at.is_(None))
                        .order_by(ListShare.created_at, ListShare.id)).all()
    counts = dict(db.execute(select(Entry.added_by, func.count()).where(
        Entry.list_id == list_id, Entry.deleted_at.is_(None), Entry.added_by.is_not(None))
        .group_by(Entry.added_by)).all())
    return [{"id": account_id, "since": since.isoformat(), "added": int(counts.get(account_id, 0))}
            for account_id, since in shares]


def guest_list_ids(db: Session, list_ids: list[int]) -> set[int]:
    """The lists among these with a link for guests that holds (the globe of the sidebar, MARK-12 AC-11)."""
    if not list_ids or not settings_service.get(db, "guest_links"):
        return set()
    now = utcnow()
    return set(db.scalars(select(ListGuestLink.list_id).where(
        ListGuestLink.list_id.in_(list_ids),
        (ListGuestLink.expires_at.is_(None)) | (ListGuestLink.expires_at > now))))


def drop_guest_link(db: Session, list_id: int) -> None:
    """The list went into the trash: its link ends now, back from the trash the old address stays dead (D18)."""
    nexteilen.guest.drop(TeilenStore(db), KIND, list_id)


def hand_over_for(db: Session, account_id: int, given: Mapping[str, object] | None) -> nexteilen.handover.Outcome:
    """The deletion of an account (EC-2): the chosen person takes each shared list over; without a choice the list
    goes into the trash (with the account: back with it within its 30 days) and its link ends. Nothing is committed
    here: the deletion of the account does it in the same transaction."""
    store = TeilenStore(db)
    choices = nexteilen.handover.read_choices(given or {})
    outcome = nexteilen.handover.apply(store, account_id, choices)
    now = utcnow()
    for _kind, thing_id in outcome.trash:
        row = db.get(BookmarkList, int(thing_id))
        if row is not None and row.deleted_at is None:
            row.deleted_at, row.deleted_by, row.with_account = now, account_id, True
    db.flush()
    return outcome


def _new_entries(db: Session, account_id: int, list_ids: list[int], since: datetime,
                 until: datetime) -> list[tuple[int, str, int]]:
    """Who added entries to the shared lists of the account, for its daily and weekly notice (MARK-8 with MARK-10):
    per list and person the number, the account's own entries left out."""
    rows = db.execute(select(Entry.list_id, Entry.added_by, func.count()).where(
        Entry.list_id.in_(list_ids), Entry.deleted_at.is_(None), Entry.added_by.is_not(None),
        Entry.added_by != account_id, Entry.created_at > since, Entry.created_at <= until)
        .group_by(Entry.list_id, Entry.added_by)).all()
    out = []
    for list_id, added_by, count in rows:
        person = db.get(Account, added_by)
        if person is not None and person.deleted_at is None:
            out.append((int(list_id), nexpost.letters.one_line(person.display_name or person.name, 100), int(count)))
    return out


_installed = False


def install() -> None:
    global _installed
    if _installed:
        return
    _installed = True
    configure()
    notify.NEW_ENTRIES.append(_new_entries)
    lists.ON_TRASH.append(drop_guest_link)
    lists.GUEST_LINKED.append(guest_list_ids)
