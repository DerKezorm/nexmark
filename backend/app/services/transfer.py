"""What import (MARK-15) and export (MARK-16) share: where their files wait, the form of nexmark's own ZIP, and the
small helpers both need.

Files wait in ``<data_dir>/transfer/imports/<id>/`` and ``<data_dir>/transfer/exports/<id>/``; they belong to their row
and go with it. The folder is not part of the backup: an import is a passing step, an export lasts seven days.

**nexmark's ZIP** ("Alles (ZIP mit JSON)", read again by the import): ``nexmark.json`` at the top with ``format``
``nexmark-export`` and ``format_version``; a newer version than ``FORMAT_VERSION`` is refused, an older one read.
Version 1::

    {"format": "nexmark-export", "format_version": 1, "app_version": "0.1.0", "created_at": "<iso>",
     "lists": [{"key": "l1", "name": "Reisen", "inbox": false, "color": "blue", "symbol": "bookmark",
                "watch_defaults": [<spec>], "default_view": "rows" | "tiles" | "masonry", "owner": "Anna" | null}],
     "entries": [{"list": "l1", "url": "https://…", "title": "<own title or null>", "page_title": "…",
                  "description": "…", "note": "…", "tags": ["…"], "created_at": "<iso>",
                  "watchers": [<spec>] | null (follows the list's defaults), "price": 12.5 | null,
                  "price_text": "12,50 €", "dead": false, "preview": "entries/7/preview.jpg" | null,
                  "versions": [{"created_at": "<iso>", "reason": "first", "kind": "page", "title": "…",
                                "final_url": "…", "via_browser": true, "text": "entries/7/3/text.txt" | null,
                                "shot": "entries/7/3/shot.jpg" | null, "shot_width": 1280, "shot_height": 4000,
                                "shot_cut": false, "boxes": "entries/7/3/boxes.json" | null,
                                "file": "entries/7/3/file.pdf" | null, "file_type": "application/pdf",
                                "areas": {"<selector>": "<text>"} | null}]}]}

Paths inside the ZIP are only ever read as members, never written to the disk under their name.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from ..config import get_settings

FORMAT = "nexmark-export"
FORMAT_VERSION = 1
MANIFEST = "nexmark.json"


def root() -> Path:
    return get_settings().data_dir / "transfer"


def folder(kind: str, job_id: int) -> Path:
    """The folder of one import or export (``kind``: ``imports`` or ``exports``)."""
    return root() / kind / str(int(job_id))


def remove(kind: str, job_id: int) -> None:
    shutil.rmtree(folder(kind, job_id), ignore_errors=True)


def one_line(text: object, most: int) -> str:
    """A name or title as stored: one line, blanks at the ends gone, cut at ``most`` characters (MARK-15 EC-8)."""
    return " ".join(str(text or "").split())[:most]
