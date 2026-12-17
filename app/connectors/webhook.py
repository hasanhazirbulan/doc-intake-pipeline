"""POST each approved invoice as JSON to a webhook.

Point WEBHOOK_URL at a Zapier/Make catch hook, a Google Apps Script web app that
appends to the client's sheet, or any internal endpoint.
"""

from __future__ import annotations

from decimal import Decimal

import httpx

from app.config import settings

FIELDS = ("id", "vendor_name", "invoice_number", "invoice_date", "due_date",
          "po_number", "currency", "subtotal", "tax", "total", "line_items")


def _jsonable(v):
    return float(v) if isinstance(v, Decimal) else v


def export_webhook(invoices: list[dict]) -> dict[int, str]:
    if not settings.webhook_url:
        raise RuntimeError("CONNECTORS includes 'webhook' but WEBHOOK_URL is not set")
    done: dict[int, str] = {}
    with httpx.Client(timeout=15) as http:
        for inv in invoices:
            payload = {k: _jsonable(inv.get(k)) for k in FIELDS}
            r = http.post(settings.webhook_url, json=payload)
            if r.is_success:
                done[inv["id"]] = f"webhook:{r.status_code}"
    return done
