"""Logging, from the shared module ``log`` (``app/vendor/nexlog``, bauplaene/log 1.0.0).

nexmark writes its log to ``data/logs/nexmark.log``. The file rolls over at a size limit, three older files are
kept, and files older than 14 days are deleted. Four levels (``quiet``, ``normal``, ``detailed``, ``trace``); the two
deep ones switch themselves off; ``NEXMARK_LOG_LEVEL`` overrides the stored level. All of it lives in the module now;
this file only tells it what is nexmark's own and keeps the names every caller used (``from app.services import
logs``).

Messages are English on purpose: log lines end up in bug reports and web searches. ``tests/test_log_language.py``
keeps that rule.

⚠️ What never goes into the log, at any level: names of lists, titles, notes and addresses of entries, page contents,
search terms, comments, passwords, tokens, keys, session identifiers. Sizes, counts, accounts and results do.
``tests/test_log_secrets.py`` scans the code for the obvious mistakes; the module's blacking out is the net below that
rule.
"""

from __future__ import annotations

from pathlib import Path

from .. import private
from ..config import get_settings
from ..vendor import nexlog

# The names of the module, as nexmark's callers know them.
from ..vendor.nexlog import *

#: The prefixes of nexmark's tokens: the frame's ``nxa_``, paired devices ``nmd_``, the keys of programs ``nmk_`` (the
#: browser extension and MCP keys, MARK-13 and MARK-17), the refresh tokens and codes of connected programs ``nmr_`` and
#: ``nmc_``: what follows them never reaches the log.
KEY_PREFIXES = ("nxa_", "nmd_", "nmk_", "nmr_", "nmc_")
#: Path segments followed by a secret of nexmark's own: the address of a list's link for guests (``/g/<token>`` and
#: ``/api/g/<token>``, MARK-12).
TOKEN_PATHS: tuple[str, ...] = ("g",)
#: Query parameters that carry a secret of nexmark's own: a guest's ticket (``?t=``, MARK-12).
QUERY_KEYS: tuple[str, ...] = ("t",)


def configure(log_dir: Path | None = None) -> None:
    """What the module needs of nexmark: its name, folder, environment variable and rules. Done once on import, so
    every caller (the start, the tests) finds it configured. ``log_dir``: another folder (the contract tests)."""
    nexlog.configure(
        nexlog.AppConfig(
            app_name="nexmark",
            log_dir=log_dir if log_dir is not None else (lambda: get_settings().data_dir / "logs"),
            env_level=lambda: get_settings().log_level or "",
            key_prefixes=KEY_PREFIXES,
            token_paths=TOKEN_PATHS,
            query_keys=QUERY_KEYS,
            tighten=private.tighten,
        )
    )


configure()
