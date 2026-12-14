"""What goes into a backup of nexmark and how it comes back: the hooks of the shared module ``sicherung``
(``app/vendor/nexsicherung``). The module runs everything around them (names, list, schedule, keeping, upload,
download, the copy before a restore, staging and the start).

What a backup holds (MARK-1 AC-4): accounts, lists, entries, watchers, the versions of pages with their text and
their screenshots, votes, comments, settings and keys. The archive:

* ``nexmark-backup.json`` (the manifest, written last), ``database/nexmark.db``, ``secret.key``, and every file of the
  page archive (``<data_dir>/archive``, ``Settings.archive_dir``) under ``archive/``, with its size and sha256 in the
  manifest, so the check before a restore tells a damaged archive from a good one;
* the database is a copy through SQLite's backup API, never the file (it runs in WAL mode): one consistent moment;
* the copy is then thinned by the features' ``KEEP_OUT`` steps before it is packed: each deletes from the copy what
  does not belong in a backup. The live database is never touched.
* the manifest counts what the features name in ``COUNTED`` (accounts from the start; lists, entries and watchers
  come with MARK-2, MARK-3 and MARK-5), and the module shows the counts beside the backup.

A restore swaps the page archive as a whole, then the database and the key, ends every session, and runs the
features' ``AFTER_RESTORE`` steps on the restored database (MARK-1 AC-5: watchers go on from where the backup stood).
A backup of an older version comes up to date at the next start: the schema only adds (``db.init_db``) and a setting
the backup does not know takes its default (``settings_service.DEFAULTS``, MARK-1 EC-7). One of a newer version is
refused by the module.

The archive is not encrypted: it lies in the data folder next to the database it copies. Downloading it asks for the
operator's password once more (the module).
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sqlite3
import time
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .. import private
from ..config import get_settings
from ..vendor import nexsicherung
from ..vendor.nexsicherung import Checked, Described, Schedule, tools
from ..vendor.nexsicherung.errors import BackupError
from . import settings_service, storage

logger = logging.getLogger("nexmark.backups")

MANIFEST = "nexmark-backup.json"
DATABASE_ENTRY = "database/nexmark.db"
#: The server's key: without it the sealed secrets of the database (providers, the mail password, second factors) are
#: lost after a restore on a new server.
SECRET_ENTRY = "secret.key"
#: The page archive: its folder in the data folder, and its members in a backup.
ARCHIVE = "archive"
ARCHIVE_PREFIX = "archive/"
#: A file of the page archive, relative to its folder: up to four folders deep, each part letters, digits, "_", "-"
#: and dots (never a part of dots alone). Nothing else is packed or unpacked.
ARCHIVE_NAME = re.compile(r"(?:[A-Za-z0-9_-][A-Za-z0-9._-]{0,127}/){0,4}[A-Za-z0-9_-][A-Za-z0-9._-]{0,127}")
#: Limits of what a check or a restore unpacks: the database and each archived file (the size in an archive may lie).
DATABASE_MAX = 64 * 1024**3
MEMBER_MAX = 4 * 1024**3

#: The schedule nexmark starts with: every night at 03:00, the newest 7 kept.
DEFAULT_EVERY = "daily"
DEFAULT_TIME = "03:00"
DEFAULT_KEEP = 7

#: What a damaged member raises while it unpacks (zlib's own error among them, since sicherung 1.0.1).
DAMAGE = tools.DAMAGE

#: How often the check reads the archive's database when the system does not let it for a moment, and the pause
#: between: no damage, a new copy after a pause.
DATABASE_TRIES = 3
DATABASE_PAUSE_SECONDS = 0.25

#: The members of an archive of nexmark besides the files of the page archive (``ARCHIVE_PREFIX``).
MEMBERS = (MANIFEST, DATABASE_ENTRY, SECRET_ENTRY)

#: A step that deletes from the copy of the database what does not belong in a backup. It gets the copy's connection;
#: the commit and the VACUUM after all steps are ``write_archive``'s.
KeepOut = Callable[[sqlite3.Connection], None]

#: The steps of the features, in the order they were added.
KEEP_OUT: list[KeepOut] = []

#: What the manifest counts: the name in the manifest and the facts beside a backup, and the table it counts. The
#: features add theirs (``count``): ``lists`` (MARK-2), ``entries`` (MARK-3), ``watchers`` (MARK-5).
COUNTED: dict[str, str] = {"accounts": "accounts"}

#: A step on the restored database, after the swap and before the start goes on: it gets the database's connection and
#: the page archive's folder (MARK-1 AC-5: watchers go on, a version whose screenshot is missing keeps its text). The
#: commit is ``after_restore``'s.
AfterRestore = Callable[[sqlite3.Connection, Path], None]

#: The steps of the features, in the order they were added.
AFTER_RESTORE: list[AfterRestore] = []


def keep_out(step: KeepOut) -> KeepOut:
    """Adds a step to ``KEEP_OUT`` (usable as a decorator)."""
    KEEP_OUT.append(step)
    return step


def count(name: str, table: str) -> None:
    """Counts ``table`` in every new backup's manifest under ``name`` (and in the facts beside it)."""
    COUNTED[name] = table


def after_restore_step(step: AfterRestore) -> AfterRestore:
    """Adds a step to ``AFTER_RESTORE`` (usable as a decorator)."""
    AFTER_RESTORE.append(step)
    return step


def after_restore(database: Path) -> None:
    """Runs the ``AFTER_RESTORE`` steps on the restored database, in one transaction."""
    if not AFTER_RESTORE:
        return
    connection = sqlite3.connect(database)
    try:
        for step in AFTER_RESTORE:
            step(connection, archive_root())
        connection.commit()
    finally:
        connection.close()


def archive_root() -> Path:
    return get_settings().archive_dir


def archive_files(root: Path) -> list[tuple[str, Path]]:
    """Every file of the page archive, by its path relative to the folder; nothing else that may lie there (a link, a
    name the pattern does not allow)."""
    if not root.is_dir():
        return []
    found: list[tuple[str, Path]] = []
    for path in root.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        if any(parent.is_symlink() for parent in path.parents if root in parent.parents):
            continue
        rel = path.relative_to(root).as_posix()
        if ARCHIVE_NAME.fullmatch(rel) and ".." not in rel.split("/"):
            found.append((rel, path))
    return sorted(found)


def _manifest(archive: zipfile.ZipFile) -> dict[str, Any]:
    try:
        raw = json.loads(tools.read_small(archive, MANIFEST, limit=64 * 1024 * 1024).decode("utf-8"))
    except (KeyError, ValueError, *DAMAGE) as exc:
        raise BackupError("backup_invalid", "the archive has no readable manifest") from exc
    if not isinstance(raw, dict) or not isinstance(raw.get("archive", {}), dict):
        raise BackupError("backup_invalid", "the manifest has the wrong shape")
    return raw


def _count(connection: sqlite3.Connection, table: str) -> int:
    try:
        # ``table`` is one of this file's own names, never anything from outside.
        return int(connection.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0])  # noqa: S608
    except sqlite3.DatabaseError:
        return 0


def _thin(database: Path) -> dict[str, int]:
    """Runs the ``KEEP_OUT`` steps on the copy, then gives its space back; answers the counts of the manifest."""
    connection = sqlite3.connect(database)
    try:
        for step in KEEP_OUT:
            step(connection)
        connection.commit()
        if KEEP_OUT:
            connection.execute("VACUUM")
        return {name: _count(connection, table) for name, table in COUNTED.items()}
    finally:
        connection.close()


def write_archive(target: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    """The database through the backup API, thinned, then the key, every file of the page archive with its size and
    hash, the manifest last (an archive without it is recognisably incomplete). Returns the manifest written."""
    settings = get_settings()
    database = target.with_name(target.name + ".db")
    try:
        private.new_file(database)
        tools.copy_database(settings.database_path, database)
        manifest = {**manifest, **_thin(database), "files": 0, "bytes": 0, "archive": {}}
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            archive.write(database, DATABASE_ENTRY)
            key = settings.data_dir / "secret.key"
            if key.is_file():
                archive.write(key, SECRET_ENTRY)
            for rel, full in archive_files(archive_root()):
                try:
                    size = full.stat().st_size
                    # Screenshots are packed already; deflating them again only costs time.
                    archive.write(full, ARCHIVE_PREFIX + rel, compress_type=zipfile.ZIP_STORED)
                    manifest["archive"][rel] = [size, tools.sha256_file(full)]
                except OSError as exc:
                    logger.warning("A file of the page archive could not be backed up and was left out: %s",
                                   exc.strerror)
                    continue
                manifest["files"] += 1
                manifest["bytes"] += size
            archive.writestr(MANIFEST, json.dumps(manifest, ensure_ascii=False))
    finally:
        database.unlink(missing_ok=True)
        # The settings show what nexmark takes; a new archive should be in it at once, not a minute later.
        storage.forget_footprint()
    logger.info("Backup written kind=%s accounts=%s files=%s bytes=%s", manifest.get("kind"), manifest.get("accounts"),
                manifest["files"], manifest["bytes"])
    return manifest


def _end_restored_sessions(database: Path) -> None:
    """Sign-ins stored in the backup would come back to life, even ones ended since: everybody signs in anew."""
    connection = sqlite3.connect(database)
    try:
        if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='auth_sessions'").fetchone():
            connection.execute("DELETE FROM auth_sessions")
            connection.commit()
    finally:
        connection.close()


class NexmarkHooks(nexsicherung.AppHooks):
    # --- What goes in

    def pack(self, target: Path, *, kind: str, note: str, created: str) -> None:
        from .. import __version__

        write_archive(target, {"version": __version__, "created": created, "kind": kind, "note": note})

    def describe(self, path: Path) -> Described:
        try:
            with zipfile.ZipFile(path) as archive:
                manifest = _manifest(archive)
                if DATABASE_ENTRY not in archive.namelist():
                    raise BackupError("backup_invalid", "the archive holds no database")
        except zipfile.BadZipFile as exc:
            raise BackupError("backup_invalid", "not a ZIP archive") from exc
        return Described(
            created=str(manifest.get("created") or "") or None, kind=str(manifest.get("kind") or "manual"),
            note=str(manifest.get("note") or ""), version=str(manifest.get("version") or ""),
            facts={**{name: int(manifest.get(name) or 0) for name in COUNTED},
                   "files": int(manifest.get("files") or 0)},
        )

    def check(self, path: Path, *, viewer: Any = None, archive_password: str | None = None) -> Checked:
        """The trial run: is the archive whole, the database and every file of the page archive against its size and
        hash, and nothing unknown in it? What a restore would change in the page archive goes into ``details``."""
        scratch = nexsicherung.archives.scratch("check")
        damaged: list[str] = []
        try:
            with zipfile.ZipFile(path) as archive:
                manifest = _manifest(archive)
                listed: dict[str, list[Any]] = manifest.get("archive", {})
                members = {info.filename: info for info in archive.infolist()}
                try:
                    database_ok = DATABASE_ENTRY in members and tools.read_database(
                        archive, DATABASE_ENTRY, scratch, limit=DATABASE_MAX, tries=DATABASE_TRIES,
                        pause=DATABASE_PAUSE_SECONDS)
                except (BackupError, *DAMAGE):
                    database_ok = False
                if not database_ok:
                    logger.warning("The database in the backup is damaged or could not be read name=%s", path.name)
                for rel, value in listed.items():
                    member = members.get(ARCHIVE_PREFIX + rel)
                    if member is None or tools.safe_member(member.filename, ARCHIVE_PREFIX, ARCHIVE_NAME) != rel \
                            or member.file_size != value[0]:
                        damaged.append(rel)
                        continue
                    try:
                        if tools.sha256_member(archive, member, limit=MEMBER_MAX) != (value[0], value[1]):
                            damaged.append(rel)
                    except (BackupError, *DAMAGE):
                        damaged.append(rel)
                damaged += [name for name, info in members.items() if not info.is_dir() and name not in MEMBERS
                            and tools.safe_member(name, ARCHIVE_PREFIX, ARCHIVE_NAME) not in listed]
        except zipfile.BadZipFile as exc:
            raise BackupError("backup_invalid", "not a ZIP archive") from exc
        finally:
            try:
                scratch.unlink(missing_ok=True)
            except OSError:
                # Still held for a moment: a hidden name the module tidies away later.
                pass
        current = dict(archive_files(archive_root()))
        details = {
            "would_add": sum(1 for rel in listed if rel not in current),
            "would_remove": sum(1 for rel in current if rel not in listed),
        }
        return Checked(database_ok=database_ok, files_ok=not damaged, damaged=sorted(damaged), details=details)

    # --- How it comes back, at the next start

    def unpack(self, path: Path, pending: Path, *, archive_password: str | None = None) -> None:
        with zipfile.ZipFile(path) as archive:
            manifest = _manifest(archive)
            tools.extract(archive, DATABASE_ENTRY, pending / "nexmark.db", limit=DATABASE_MAX)
            if SECRET_ENTRY in archive.namelist():
                (pending / "secret.key").write_bytes(tools.read_small(archive, SECRET_ENTRY, limit=4096))
            (pending / ARCHIVE).mkdir()
            for rel in manifest.get("archive", {}):
                if not ARCHIVE_NAME.fullmatch(rel) or ".." in rel.split("/"):
                    raise BackupError("backup_damaged", "a file name leaves its folder")
                target = pending / ARCHIVE / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                tools.extract(archive, ARCHIVE_PREFIX + rel, target, limit=MEMBER_MAX)

    def tidy(self) -> None:
        """At every start: what an earlier restore set aside. What a stopped backup left behind the module clears
        itself before this."""
        root = archive_root()
        if not root.parent.is_dir():
            return
        for leftover in root.parent.glob(f"{root.name}.replaced-*"):
            if leftover.is_dir() and not leftover.is_symlink() and not tools.remove_tree(leftover):
                logger.warning("A folder set aside by a restore could not be removed yet name=%s", leftover.name)

    def apply(self, pending: Path) -> None:
        """The page archive belongs to nexmark alone: it is swapped as a whole, the old one set aside until the end;
        then the database (its WAL left behind would be read into the restored one) and the key. All or nothing: on a
        failure the page archive, the database and the key from before are put back."""
        settings = get_settings()
        root = archive_root()
        target = settings.database_path
        key = settings.data_dir / "secret.key"
        stamp = time.time_ns()
        aside = root.with_name(f"{root.name}.replaced-{stamp}")
        database_aside = target.with_name(f"{target.name}.replaced-{stamp}")
        key_aside = key.with_name(f"{key.name}.replaced-{stamp}")
        moved = database_moved = key_moved = False
        try:
            if root.exists():
                os.rename(root, aside)
                moved = True
            incoming = pending / ARCHIVE
            if incoming.is_dir():
                shutil.move(str(incoming), str(root))
            else:
                root.mkdir(parents=True)
            for suffix in ("-wal", "-shm", "-journal"):
                target.with_name(target.name + suffix).unlink(missing_ok=True)
            if target.exists():
                os.replace(target, database_aside)
                database_moved = True
            shutil.copyfile(pending / "nexmark.db", target)
            _end_restored_sessions(target)
            after_restore(target)
            if (pending / "secret.key").is_file():
                if key.exists():
                    os.replace(key, key_aside)
                    key_moved = True
                shutil.copyfile(pending / "secret.key", key)
                private.tighten(key)
        except Exception:
            logger.exception("Restoring the backup failed, the previous state is put back")
            if moved:
                if root.exists():
                    tools.remove_tree(root)
                os.rename(aside, root)
            if database_moved:
                os.replace(database_aside, target)
            if key_moved:
                os.replace(key_aside, key)
            raise
        if database_moved:
            database_aside.unlink(missing_ok=True)
        if key_moved:
            key_aside.unlink(missing_ok=True)
        if moved:
            tools.remove_tree(aside)
        logger.info("Backup restored")

    # --- The schedule, under nexmark's own keys

    def load_schedule(self) -> Schedule:
        from ..db import SessionLocal

        with SessionLocal() as db:
            every = settings_service.get(db, "backup_schedule")
            at = settings_service.get(db, "backup_time")
            keep = settings_service.get(db, "backup_keep")
        return Schedule(
            every=every if every in nexsicherung.EVERY else DEFAULT_EVERY,
            time=at if isinstance(at, str) and nexsicherung.model.TIME.match(at) else DEFAULT_TIME,
            keep=keep if isinstance(keep, int) and nexsicherung.model.KEEP_MIN <= keep <= nexsicherung.model.KEEP_MAX
            else DEFAULT_KEEP,
        )

    def save_schedule(self, schedule: Schedule) -> None:
        from ..db import SessionLocal

        with SessionLocal() as db:
            settings_service.save(db, {"backup_schedule": schedule.every, "backup_time": schedule.time,
                                       "backup_keep": schedule.keep})


def configure() -> NexmarkHooks:
    """The module set up for nexmark: its folders, version and hooks. At the start, before ``apply_pending``; done on
    import too, so the tests find it configured."""
    from .. import __version__

    settings = get_settings()
    hooks = NexmarkHooks()
    nexsicherung.configure(nexsicherung.AppConfig(
        app_name="nexmark", data_dir=settings.data_dir, version=__version__, hooks=hooks,
        database_path=settings.database_path, parts={"archive": (ARCHIVE,)},
    ))
    return hooks
