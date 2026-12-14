"""Whether a newer nexmark is out: nexmark's side of the shared module ``vendor/nexupdates`` (updates 0.1.1).

The module asks the public GitHub API for the newest release, at most once a day, and only while the operator wants it
(``update_check``; nothing stored: on, decision U9). Nothing goes out but the question itself: no names, no files,
no settings, not even the server's version. Off means "not by itself": the operator's button still asks.

nexmark has no bell (U19) and pairs no devices (no module geraete yet, so no device of an operator can want new
versions, U24 since updates 0.1.3): there is no one to tell in the background, so nothing looks by itself; the
question goes out only when an operator opens "Über nexmark" (once a day at most) or presses "Jetzt nachsehen". A
member sees only the own version (U2, U15). While the repository is not public, GitHub answers "not found" and the
card says "Noch keine Veröffentlichung gefunden." (U20).
"""

from __future__ import annotations

from sqlalchemy.exc import SQLAlchemyError

from .. import __version__
from ..config import get_settings
from ..db import SessionLocal
from ..models import Setting
from ..vendor import nexupdates
from ..vendor.nexupdates import (  # noqa: F401  (the names of before stand here)
    INTERVAL,
    MAX_ANSWER,
    RETRY,
    State,
    at_setup,
    forget,
    is_newer,
    parse,
    state,
)
from . import settings_service

REPO = "DerKezorm/nexmark"
REPO_URL = f"https://github.com/{REPO}"
RELEASES_URL = f"{REPO_URL}/releases"
#: The project page: nexmark has none apart from its repository, as before (the about page leaves the row out then).
PROJECT_URL = REPO_URL
#: The setting the switch lives under, as before the module.
SWITCH = "update_check"


def read_switch() -> bool | None:
    """The switch as stored; None while nothing is stored (the default of ``settings_service`` does not count)."""
    try:
        with SessionLocal() as db:
            row = db.get(Setting, SWITCH)
    except SQLAlchemyError:
        return None
    return None if row is None or row.value is None else bool(row.value)


def write_switch(on: bool) -> None:
    with SessionLocal() as db:
        settings_service.save(db, {SWITCH: bool(on)})


def configure() -> nexupdates.AppConfig:
    """At the start (and again by tests): nexmark's name, version, repository and switch. No bell (U19)."""
    return nexupdates.configure(nexupdates.AppConfig(
        app_name="nexmark",
        version=lambda: __version__,
        repo=REPO,
        project_url=PROJECT_URL,
        update_url=lambda: get_settings().update_url,
        read_switch=read_switch,
        write_switch=write_switch,
        on_newer=None,
        # No paired devices (no module geraete yet): no device ever wants new versions (U24), U19 stays as it is.
        devices_want=None,
        on_devices=None,
    ))


configure()
