"""Pull unread emails from a mailbox (e.g. the client's invoices@ address).

Each message is stored as a raw .eml document, so attachments and body are handled by
the same loader as a forwarded email dropped in the inbox folder.
"""

from __future__ import annotations

import imaplib

from app.config import settings


def fetch_unread() -> list[tuple[str, bytes]]:
    """Return (filename, raw_bytes) for each unread message, marking them as read."""
    if not settings.imap_host:
        return []
    found: list[tuple[str, bytes]] = []
    with imaplib.IMAP4_SSL(settings.imap_host) as box:
        box.login(settings.imap_user, settings.imap_password)
        box.select(settings.imap_folder)
        _, ids = box.search(None, "UNSEEN")
        for msg_id in ids[0].split():
            _, data = box.fetch(msg_id, "(RFC822)")
            raw = data[0][1] if data and isinstance(data[0], tuple) else b""
            if raw:
                found.append((f"imap-{msg_id.decode()}.eml", raw))
    return found
