"""Write approved invoices as a bills import CSV.

The columns follow QuickBooks Online's bill import layout (one row per line item,
rows sharing a Bill No. become one bill). Before going live, download the client's
own import template and adjust COLUMNS / the account mapping to match it exactly.
"""

from __future__ import annotations

import csv
import os
from datetime import datetime

from app.config import settings

COLUMNS = ["Bill No", "Supplier", "Bill Date", "Due Date", "Memo",
           "Account", "Line Description", "Line Amount", "Currency"]

DEFAULT_ACCOUNT = os.environ.get("DEFAULT_EXPENSE_ACCOUNT", "Cost of Goods Sold")


def _rows(inv: dict) -> list[list]:
    memo = f"PO {inv['po_number']}" if inv.get("po_number") else ""
    base = [inv["invoice_number"], inv["vendor_name"], inv["invoice_date"],
            inv["due_date"] or "", memo, DEFAULT_ACCOUNT]
    lines = [li for li in (inv["line_items"] or []) if li.get("amount") is not None]
    # Use line detail only when it still adds up to what's being booked (a reviewer
    # may have corrected the subtotal); otherwise book one line for the total.
    target = inv["subtotal"] if inv["subtotal"] is not None else inv["total"]
    if lines and target is not None and abs(sum(li["amount"] for li in lines) - float(target)) < 0.02:
        rows = [base + [li["description"], f"{li['amount']:.2f}", inv["currency"] or ""]
                for li in lines]
        if inv["tax"]:
            rows.append(base + ["Sales tax", f"{float(inv['tax']):.2f}", inv["currency"] or ""])
        return rows
    return [base + ["Invoice total", f"{float(inv['total']):.2f}", inv["currency"] or ""]]


def export_csv(invoices: list[dict]) -> dict[int, str]:
    if not invoices:
        return {}
    settings.export_dir.mkdir(parents=True, exist_ok=True)
    path = settings.export_dir / f"bills-{datetime.now():%Y%m%d-%H%M%S}.csv"
    with path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(COLUMNS)
        for inv in invoices:
            writer.writerows(_rows(inv))
    return {inv["id"]: path.name for inv in invoices}
