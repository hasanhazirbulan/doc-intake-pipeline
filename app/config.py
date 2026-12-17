"""Runtime configuration, read from environment variables (see .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass
class Settings:
    database_url: str = field(
        default_factory=lambda: _env(
            "DATABASE_URL", "postgresql://intake:intake@localhost:5432/intake"
        )
    )
    claude_model: str = field(default_factory=lambda: _env("CLAUDE_MODEL", "claude-opus-5-5"))
    claude_effort: str = field(default_factory=lambda: _env("CLAUDE_EFFORT", "medium"))

    # Any field the model rates below this goes to human review.
    confidence_threshold: float = field(
        default_factory=lambda: float(_env("CONFIDENCE_THRESHOLD", "0.85"))
    )
    # Invoices above this amount always get a human look, however confident the model is.
    review_amount_over: float = field(
        default_factory=lambda: float(_env("REVIEW_AMOUNT_OVER", "5000"))
    )

    inbox_dir: Path = field(default_factory=lambda: Path(_env("INBOX_DIR", "./inbox")))
    export_dir: Path = field(default_factory=lambda: Path(_env("EXPORT_DIR", "./exports")))

    # Comma-separated list of connectors to send approved invoices to: csv, webhook
    connectors: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            c.strip() for c in _env("CONNECTORS", "csv").split(",") if c.strip()
        )
    )
    webhook_url: str = field(default_factory=lambda: _env("WEBHOOK_URL", ""))

    # Known suppliers: invoices from anyone else are flagged for review.
    known_vendors_file: Path = field(
        default_factory=lambda: Path(_env("KNOWN_VENDORS_FILE", "./samples/known_vendors.txt"))
    )

    # Optional IMAP mailbox to pull invoices from.
    imap_host: str = field(default_factory=lambda: _env("IMAP_HOST", ""))
    imap_user: str = field(default_factory=lambda: _env("IMAP_USER", ""))
    imap_password: str = field(default_factory=lambda: _env("IMAP_PASSWORD", ""))
    imap_folder: str = field(default_factory=lambda: _env("IMAP_FOLDER", "INBOX"))

    # Baseline for the before/after report: minutes the client spent per invoice by hand.
    manual_minutes_per_invoice: float = field(
        default_factory=lambda: float(_env("MANUAL_MINUTES_PER_INVOICE", "6"))
    )
    # Minutes a person still spends on an invoice that lands in the review queue.
    review_minutes_per_invoice: float = field(
        default_factory=lambda: float(_env("REVIEW_MINUTES_PER_INVOICE", "1.5"))
    )


settings = Settings()
