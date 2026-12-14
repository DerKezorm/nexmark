"""The browser extension (MARK-13): what each account chose for it, and the codes of a connection being made.

- ``extension_prefs``: per account "Klick aufs Symbol speichert in" (``target``: ``last``, ``ask`` or a list's number),
  "Glocke im Symbol zeigen" (``bell``) and the lists it last saved into through the extension (``recent``, newest
  first), and when the extension sends the page from the browser along (MARK-32: ``capture_always``,
  ``capture_lists``). The same in every browser of the account.
- ``extension_codes``: a code the connect page hands the extension after the account allowed it in a browser tab;
  only its SHA-256 is kept, with the PKCE challenge of the extension that asked. It is good once, for five minutes.

A connected browser itself is a row of ``api_tokens`` with the kind ``extension`` (``services/apitokens``): its key
``nmk_…`` is shown once to the extension and kept as its SHA-256; "Trennen" deletes the row.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, false, true
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, UtcDateTime, utcnow

#: "Zuletzt benutzte Liste", the factory value (AC-17).
TARGET_LAST = "last"
#: "Immer fragen": a click on the symbol opens the choice of lists.
TARGET_ASK = "ask"
#: How many lists "Zuletzt benutzt" remembers.
RECENT_MOST = 5


class ExtensionPrefs(Base):
    __tablename__ = "extension_prefs"

    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    target: Mapped[str] = mapped_column(String(16), default=TARGET_LAST, server_default=TARGET_LAST)
    bell: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    recent: Mapped[Any] = mapped_column(JSON, default=list)
    #: MARK-32 AC-3: "Beim Speichern immer mitschicken" (own lists without sharing or a guest link) and the lists
    #: with their own check under "Außerdem in diesen Listen"; nothing from the factory.
    capture_always: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    capture_lists: Mapped[Any] = mapped_column(JSON, default=list, server_default="[]")
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class ExtensionCode(Base):
    __tablename__ = "extension_codes"

    code_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    #: The PKCE challenge (S256) of the extension that opened the tab.
    challenge: Mapped[str] = mapped_column(String(128))
    #: What the list of connected browsers calls it ("Chrome auf Linux").
    name: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)
    #: The challenge's attempts with a wrong verifier; after a few the code is gone.
    tries: Mapped[int] = mapped_column(Integer, default=0)
