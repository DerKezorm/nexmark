"""How nexmark checks pages and how long it keeps their versions: the operator's settings for the whole server
(MARK-18), no limits per account.

The values lie in the table ``settings`` like every setting of the server (``settings_service.DEFAULTS``), so a value
an update brings counts from the factory (EC-8) and a backup takes them along (EC-9). The features that act on them
read them here, as one set (``current``):

- the page fetch and the archive (MARK-4): ``fetch_parallel``, ``site_gap`` (pages of one website one after the
  other, this many seconds apart, AC-6, EC-4), ``page_browser`` (AC-8, EC-11), ``home_network`` (AC-10; the wall is
  ``netguard``), ``page_pdf``/``page_html`` (MARK-24 AC-5: the copies of a version), the limits
  ``keep_versions``/``keep_text_days``/``keep_shot_days``/``keep_dead`` (AC-2, AC-11, AC-12, AC-14),
  ``archiving_paused`` (EC-7);
- the watchers (MARK-5): ``shortest_interval`` (AC-1; a stored beat below it runs at it, ``watch_spec.effective_every``,
  EC-2);
- dead pages (MARK-6): ``dead_after`` (AC-7).

Hooks the features fill:

- ``RETENTION_IMPACT``: what lower limits would delete, as ``(versions, bytes)`` (EC-1); ``RETENTION_APPLY``: delete it
  once the operator confirmed (MARK-4). Without an archive nothing goes.
- ``CHECKS``: checks and errors of today and the next check (AC-5, MARK-5); ``BROWSER``: the state of the page browser
  (AC-5, EC-6, MARK-4): ``running``, ``stopped``, ``off`` or ``none`` (not there yet).
- ``ARCHIVE_SIZES``: the bytes of archives and of screenshots (AC-3); until MARK-4 says otherwise, the image files in
  the archive folder count as screenshots.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from .. import clock
from ..config import get_settings
from ..models import OPERATOR, Account
from ..models_entries import Entry, EntryWatcher
from ..models_lists import BookmarkList
from ..vendor import nexpost
from . import cleanup, settings_service, storage, texts, watch_spec
from .post_store import PostStore

logger = logging.getLogger("nexmark.check_keep")

KEEP_VERSIONS = ("all", "100", "50", "20")
KEEP_AGE = ("always", "1y", "90d", "30d")
AGE_DAYS = {"always": None, "1y": 365, "90d": 90, "30d": 30}
#: Bounds of the numbers (EC-5): at least one page at a time and one failure, the gap a second or more.
PARALLEL = (1, 16)
GAP = (1, 3600)
DEAD_AFTER = (1, 20)
#: The keys of this page, in the order the page shows them.
KEYS = ("shortest_interval", "dead_after", "page_browser", "page_pdf", "page_html", "fetch_parallel", "site_gap",
        "home_network", "keep_versions", "keep_text", "keep_shots", "keep_dead")
SCREENSHOT_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")
BROWSER_STATES = ("running", "stopped", "off", "none")


@dataclass(frozen=True)
class CheckKeep:
    shortest_interval: str
    dead_after: int
    page_browser: bool
    fetch_parallel: int
    site_gap: int
    home_network: bool
    keep_versions: str
    keep_text: str
    keep_shots: str
    keep_dead: bool
    page_pdf: bool = True
    page_html: bool = True

    @property
    def copies(self) -> tuple[str, ...]:
        """The copies of a version the operator wants (MARK-24 AC-5)."""
        return tuple(name for name, wanted in (("pdf", self.page_pdf), ("html", self.page_html)) if wanted)

    @property
    def keep_versions_count(self) -> int | None:
        """How many versions of an entry stay (the first one always too); None: all."""
        return None if self.keep_versions == "all" else int(self.keep_versions)

    @property
    def keep_text_days(self) -> int | None:
        return AGE_DAYS[self.keep_text]

    @property
    def keep_shot_days(self) -> int | None:
        return AGE_DAYS[self.keep_shots]

    def values(self) -> dict[str, Any]:
        return asdict(self)


class Invalid(ValueError):
    """A value the page may not store (EC-5); ``field`` names it."""

    def __init__(self, field_name: str) -> None:
        super().__init__(field_name)
        self.field = field_name


@dataclass(frozen=True)
class Checks:
    today: int = 0
    errors: int = 0
    next_at: datetime | None = None


@dataclass
class Metrics:
    watchers: int = 0
    accounts: int = 0
    checks: Checks = field(default_factory=Checks)
    browser: str = "none"


RETENTION_IMPACT: list[Callable[[Session, CheckKeep, CheckKeep], tuple[int, int]]] = []
RETENTION_APPLY: list[Callable[[Session, CheckKeep], None]] = []
CHECKS: list[Callable[[Session, datetime], Checks]] = []
BROWSER: list[Callable[[], str]] = []
ARCHIVE_SIZES: list[Callable[[Path], tuple[int, int]]] = []


def _int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def current(db: Session) -> CheckKeep:
    """The settings as they count now; a stored value that is no longer allowed counts as the factory's."""
    raw = settings_service.get_all(db)
    defaults = settings_service.DEFAULTS

    def pick(key: str, allowed: tuple[str, ...]) -> str:
        value = str(raw.get(key))
        return value if value in allowed else str(defaults[key])

    def number(key: str, bounds: tuple[int, int]) -> int:
        value = _int(raw.get(key), int(defaults[key]))
        return value if bounds[0] <= value <= bounds[1] else int(defaults[key])

    return CheckKeep(
        shortest_interval=pick("shortest_interval", watch_spec.SHORTEST),
        dead_after=number("dead_after", DEAD_AFTER),
        page_browser=bool(raw.get("page_browser")),
        fetch_parallel=number("fetch_parallel", PARALLEL),
        site_gap=number("site_gap", GAP),
        home_network=bool(raw.get("home_network")),
        keep_versions=pick("keep_versions", KEEP_VERSIONS),
        keep_text=pick("keep_text", KEEP_AGE),
        keep_shots=pick("keep_shots", KEEP_AGE),
        keep_dead=bool(raw.get("keep_dead")),
        page_pdf=bool(raw.get("page_pdf")),
        page_html=bool(raw.get("page_html")),
    )


def clean(raw: dict[str, Any]) -> CheckKeep:
    """A whole set from the page, or ``Invalid`` naming the first value that may not be stored (EC-5)."""

    def choice(key: str, allowed: tuple[str, ...]) -> str:
        value = raw.get(key)
        if not isinstance(value, str) or value not in allowed:
            raise Invalid(key)
        return value

    def number(key: str, bounds: tuple[int, int]) -> int:
        value = raw.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or not bounds[0] <= value <= bounds[1]:
            raise Invalid(key)
        return value

    def flag(key: str, default: bool | None = None) -> bool:
        value = raw.get(key, default)
        if not isinstance(value, bool):
            raise Invalid(key)
        return value

    return CheckKeep(
        shortest_interval=choice("shortest_interval", watch_spec.SHORTEST),
        dead_after=number("dead_after", DEAD_AFTER),
        page_browser=flag("page_browser"),
        fetch_parallel=number("fetch_parallel", PARALLEL),
        site_gap=number("site_gap", GAP),
        home_network=flag("home_network"),
        keep_versions=choice("keep_versions", KEEP_VERSIONS),
        keep_text=choice("keep_text", KEEP_AGE),
        keep_shots=choice("keep_shots", KEEP_AGE),
        keep_dead=flag("keep_dead"),
        # A client from before MARK-24 sends no copies: they stay on.
        page_pdf=flag("page_pdf", True),
        page_html=flag("page_html", True),
    )


def _rank(value: int | None) -> float:
    return float("inf") if value is None else float(value)


def keeps_less(old: CheckKeep, new: CheckKeep) -> bool:
    """Whether the new set may delete what the old one kept (EC-1): fewer versions, shorter ages, the copy of dead
    pages no longer kept for good."""
    return (
        _rank(new.keep_versions_count) < _rank(old.keep_versions_count)
        or _rank(new.keep_text_days) < _rank(old.keep_text_days)
        or _rank(new.keep_shot_days) < _rank(old.keep_shot_days)
        or (old.keep_dead and not new.keep_dead)
    )


def impact(db: Session, old: CheckKeep, new: CheckKeep) -> tuple[int, int]:
    """How many versions and bytes the new limits would delete (EC-1); nothing while there is no archive."""
    if not keeps_less(old, new):
        return 0, 0
    versions = 0
    size = 0
    for hook in RETENTION_IMPACT:
        found_versions, found_bytes = hook(db, old, new)
        versions += found_versions
        size += found_bytes
    return versions, size


def save(db: Session, old: CheckKeep, new: CheckKeep) -> None:
    """Stores the set (the last one saved counts, EC-10); when it keeps less, the archive deletes what it no longer
    keeps (the caller asked first, EC-1)."""
    settings_service.save(db, new.values(), commit=False)
    db.commit()
    if keeps_less(old, new):
        for hook in RETENTION_APPLY:
            hook(db, new)


# --- Numbers of the page (AC-3, AC-5) --------------------------------------------------------------------------------


def _watched(db: Session) -> Any:
    """The entries that are watched: not in the trash, in a list not in the trash, with watchers (an entry that
    follows its list's defaults has them as rows too)."""
    own = exists().where(EntryWatcher.entry_id == Entry.id)
    return (
        select(Entry.id, BookmarkList.owner_id)
        .join(BookmarkList, BookmarkList.id == Entry.list_id)
        .where(Entry.deleted_at.is_(None), BookmarkList.deleted_at.is_(None), own)
    )


def metrics(db: Session) -> Metrics:
    watched = _watched(db).subquery()
    watchers = int(db.scalar(select(func.count()).select_from(watched)) or 0)
    accounts = int(db.scalar(select(func.count(func.distinct(watched.c.owner_id)))) or 0)
    now = clock.now()
    checks = Checks()
    for hook in CHECKS:
        found = hook(db, now)
        checks = Checks(today=checks.today + found.today, errors=checks.errors + found.errors,
                        next_at=min((at for at in (checks.next_at, found.next_at) if at), default=None))
    browser = "none"
    for hook in BROWSER:
        state = hook()
        if state in BROWSER_STATES:
            browser = state
    if browser == "running" and not current(db).page_browser:
        browser = "off"
    return Metrics(watchers=watchers, accounts=accounts, checks=checks, browser=browser)


def _archive_sizes(folder: Path) -> tuple[int, int]:
    """Archives and screenshots in the archive folder, in bytes; links are not followed."""
    archives = 0
    shots = 0
    for root, _dirs, files in os.walk(folder):
        for name in files:
            try:
                size = os.stat(os.path.join(root, name), follow_symlinks=False).st_size
            except OSError:
                continue
            if name.lower().endswith(SCREENSHOT_SUFFIXES):
                shots += size
            else:
                archives += size
    return archives, shots


@dataclass(frozen=True)
class Space:
    archives: int
    screenshots: int
    database: int
    free: int
    full: bool

    @property
    def used(self) -> int:
        return self.archives + self.screenshots + self.database


def space() -> Space:
    settings = get_settings()
    folder = settings.archive_dir
    if ARCHIVE_SIZES:
        archives, shots = ARCHIVE_SIZES[0](folder)
    else:
        archives, shots = _archive_sizes(folder) if folder.exists() else (0, 0)
    room = storage.space(settings.data_dir)
    return Space(archives=archives, screenshots=shots, database=storage.footprint(settings.data_dir).database,
                 free=room.free, full=room.full)


# --- Storage full (EC-7) ---------------------------------------------------------------------------------------------


def archiving_paused() -> bool:
    """Whether a new version may not be written now: the data folder is full (``storage.FULL_BYTES``). Checking and
    reporting go on; MARK-4 asks this before every version."""
    return storage.space(get_settings().data_dir).full


def full_since(db: Session) -> str:
    return str(settings_service.get(db, "archive_full_since") or "")


def _operators(db: Session) -> list[Account]:
    return list(db.scalars(select(Account).where(Account.role == OPERATOR, Account.deleted_at.is_(None),
                                                 Account.blocked_at.is_(None)).order_by(Account.id)))


def _mail_operators(db: Session, free: int, since: str) -> int:
    store = PostStore(db)
    if not store.mail_settings().host:
        return 0
    public = settings_service.public_url(db)
    sent = 0
    for account in _operators(db):
        to = nexpost.app_letters.recipient(store, account.id)
        if to is None:
            continue
        language = texts.language_of(to.language)
        said = texts.words(language)["full"]
        try:
            letter = nexpost.app_letters.write(
                to, kind="storage_full", subject=said["subject"], language=language,
                paragraphs=[texts.fill(said["text"], free=texts.size(free, language)), said["hint"]],
                link=f"{public}/settings/check-keep" if public else "", action=said["action"] if public else "",
                footer=said["footer"], key=f"full:{since}:{account.id}",
            )
        except (nexpost.MailError, ValueError) as exc:
            logger.warning("Storage full mail not queued reason=%s", type(exc).__name__)
            continue
        nexpost.outbox.queue(store, letter)
        sent += 1
    return sent


def watch_space(db: Session) -> bool:
    """Notes when the data folder became full and tells the operators once by mail; notes when there is room again
    (archiving goes on by itself). Answers whether it is full now."""
    room = storage.space(get_settings().data_dir)
    since = full_since(db)
    if room.full and not since:
        since = clock.now().isoformat(timespec="seconds")
        settings_service.save(db, {"archive_full_since": since}, commit=False)
        db.commit()
        sent = _mail_operators(db, room.free, since)
        db.commit()
        logger.warning("The data folder is full (%s bytes free): nexmark makes no new versions, %s operators told",
                       room.free, sent)
    elif not room.full and since:
        settings_service.save(db, {"archive_full_since": ""}, commit=False)
        db.commit()
        logger.info("The data folder has room again: nexmark archives again")
    return room.full


def _watch() -> None:
    from ..db import SessionLocal

    with SessionLocal() as db:
        watch_space(db)


cleanup.register("archive-space", _watch, every=600)
