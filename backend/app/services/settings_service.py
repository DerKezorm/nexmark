"""Operator settings in the database, with defaults."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Setting
from ..vendor.nexoidc import flow

DEFAULTS: dict[str, Any] = {
    #: The version that ran last on this data: a different one at the start makes a backup first.
    "running_version": "",
    "log_mode": "normal",
    "log_mode_until": None,
    #: off | daily | weekly | monthly (the shared module sicherung). Daily in the night unless the operator decides
    #: otherwise, at 03:00 in the server's zone; 7 kept.
    "backup_schedule": "daily",
    "backup_time": "03:00",
    "backup_keep": 7,
    #: The address people use to reach nexmark: invitation links, the OIDC redirect. Empty means
    #: ``NEXMARK_PUBLIC_URL``, and without that the request's own.
    "public_url": "",
    #: Members may sign in with a password. The operator always may: the emergency exit when OIDC fails.
    "password_login": True,
    #: Every account that signs in with a password needs a second factor; until it has one, it reaches only its
    #: account page. Accounts from OIDC bring their provider's.
    "two_factor_required": False,
    #: Ask GitHub once a day whether a newer nexmark is out (services/updates). Only the question goes out, so on.
    "update_check": True,
    #: Invitation mail: without a host nothing is sent, the link to copy is enough.
    "smtp_host": "",
    "smtp_port": 587,
    #: starttls | tls | none
    "smtp_security": "starttls",
    "smtp_user": "",
    "smtp_password_enc": "",
    "smtp_from": "",
    #: The name the system mail goes out under; empty: "nexmark" (the shared post module).
    "smtp_sender_name": "",
    #: The last mail that went out, the last error and when (the operator's mail card; the shared post module).
    "mail_last_ok_at": "",
    "mail_last_error": "",
    "mail_last_error_at": "",
    #: Passkeys may be added and used to sign in (the shared account module, part 2): on from the start.
    "passkeys_allowed": True,
    #: The address public links start with (``https://host[:port]``, no path); empty: the normal address. The wall of
    #: ``guest_host`` stands from the start; the field to fill it in comes with the public links (MARK-12).
    "guest_url": "",
    #: Accounts may make links for guests to their lists (the operator's switch of the module teilen, Server ›
    #: General; MARK-12 EC-5). On from the start.
    "guest_links": True,
    #: The shortest beat any watcher may run at on this server (MARK-18 AC-1): ``15m``, ``30m`` or ``1h``; the operator
    #: can only raise it.
    "shortest_interval": "15m",
    #: Whether nexmark may fetch addresses in the home network (D8; MARK-18 offers it): off, such an address is kept as
    #: a bookmark without fetching.
    "home_network": False,
    #: How nexmark checks pages and how long it keeps their versions (MARK-18; read through ``services/check_keep.py``).
    "fetch_parallel": 2,
    "site_gap": 30,
    "dead_after": 3,
    "page_browser": True,
    #: MARK-24 AC-5: every version the page browser makes also as a PDF and as one HTML file.
    "page_pdf": True,
    "page_html": True,
    "keep_versions": "all",
    "keep_text": "always",
    "keep_shots": "always",
    "keep_dead": True,
    #: Since when the data folder is too full for new versions (ISO moment, empty: not full); one mail per time.
    "archive_full_since": "",
    #: The key module's switch for API keys: nexmark has none, so it stays on and is never shown.
    "api_enabled": True,
    #: "MCP-Zugang" (Server › Verbindungen › Schnittstellen, MARK-17 AC-13): off on every installation.
    "mcp_enabled": False,
    #: The settings of the shared module mcp below it; ``None``: the module's default.
    "mcp_programs": None,
    "mcp_max_level": None,
    "mcp_blocked_tools": None,
}


def get(db: Session, key: str) -> Any:
    row = db.get(Setting, key)
    if row is None:
        return DEFAULTS.get(key)
    return row.value


def get_all(db: Session) -> dict[str, Any]:
    values = dict(DEFAULTS)
    for row in db.scalars(select(Setting)):
        values[row.key] = row.value
    return values


def save(db: Session, changes: dict[str, Any], *, commit: bool = True) -> None:
    for key, value in changes.items():
        if key not in DEFAULTS:
            raise KeyError(key)
        row = db.get(Setting, key)
        if row is None:
            db.add(Setting(key=key, value=value))
        else:
            row.value = value
    if commit:
        db.commit()
    else:
        db.flush()


def normalize_public_url(value: str) -> str:
    """``scheme://host[:port]`` and nothing else, or empty. ``ValueError`` for anything people could not type into
    a browser: no other schemes, no credentials, no path, no query, nothing the shared sign-in module refuses."""
    text = value.strip()
    if not text:
        return ""
    parts = urlsplit(text)
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        raise ValueError("scheme or host")
    if parts.username or parts.password or parts.query or parts.fragment or parts.path not in ("", "/"):
        raise ValueError("path, query or credentials")
    try:
        parts.port  # noqa: B018 - raises ValueError when the port is not a number
    except ValueError as exc:
        raise ValueError("port") from exc
    # Never more than the sign-in module takes (the host's letters, at most 199 characters): what it refuses is no
    # address here either, or the authentik card and the sign-in would disagree about it.
    return flow.clean_public_url(f"{parts.scheme.lower()}://{parts.netloc}")


def public_url(db: Session) -> str:
    """The public address without a trailing slash: the setting, otherwise the environment, otherwise empty."""
    stored = str(get(db, "public_url") or "").strip().rstrip("/")
    return stored or get_settings().public_url.strip().rstrip("/")
