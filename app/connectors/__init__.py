"""Send approved invoices to the tool the client already uses.

A connector takes a batch of invoice rows and returns {invoice_id: reference} for the
ones it delivered. Anything it doesn't return stays approved and is retried next run.
"""

from __future__ import annotations

from collections.abc import Callable

from app.connectors.csv_bills import export_csv
from app.connectors.webhook import export_webhook

Connector = Callable[[list[dict]], dict[int, str]]

CONNECTORS: dict[str, Connector] = {
    "csv": export_csv,
    "webhook": export_webhook,
}
