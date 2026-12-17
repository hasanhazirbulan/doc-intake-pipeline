"""Postgres access. Plain SQL with psycopg 3; no ORM."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.config import settings
from app.models import Issue, Routed, Status
from app.validate import normalize_vendor


@contextmanager
def connect():
    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        yield conn


def init_schema() -> None:
    sql = (Path(__file__).parent.parent / "db" / "schema.sql").read_text()
    with connect() as conn:
        conn.execute(sql)


def log_event(conn, kind: str, *, document_id=None, invoice_id=None, **detail) -> None:
    conn.execute(
        "INSERT INTO events (document_id, invoice_id, kind, detail) VALUES (%s, %s, %s, %s)",
        (document_id, invoice_id, kind, Jsonb(detail)),
    )


def insert_document(conn, *, filename, source_type, source, sha256, content) -> int | None:
    """Store a new document. Returns None if the exact same file was already received."""
    row = conn.execute(
        """INSERT INTO documents (filename, source_type, source, sha256, content)
           VALUES (%s, %s, %s, %s, %s)
           ON CONFLICT (sha256) DO NOTHING RETURNING id""",
        (filename, source_type, source, sha256, content),
    ).fetchone()
    if row:
        log_event(conn, "received", document_id=row["id"], source=source, filename=filename)
        return row["id"]
    return None


def claim_next_document(conn) -> dict | None:
    """Take one pending document; safe with several workers running."""
    return conn.execute(
        """UPDATE documents SET status = 'processing'
           WHERE id = (SELECT id FROM documents WHERE status = 'pending'
                       ORDER BY received_at FOR UPDATE SKIP LOCKED LIMIT 1)
           RETURNING *"""
    ).fetchone()


def finish_document(conn, doc_id: int, *, status: str, kind=None, error=None, ms=None):
    conn.execute(
        """UPDATE documents SET status = %s, document_kind = %s, error = %s,
                  processed_at = now(), processing_ms = %s WHERE id = %s""",
        (status, kind, error, ms, doc_id),
    )


def is_duplicate(conn, vendor_key: str, invoice_number: str) -> bool:
    row = conn.execute(
        """SELECT 1 FROM invoices WHERE vendor_key = %s AND invoice_number = %s
           AND status <> 'rejected' LIMIT 1""",
        (vendor_key, invoice_number),
    ).fetchone()
    return row is not None


def insert_invoice(conn, document_id: int, routed: Routed, vendor_key: str) -> int:
    inv = routed.invoice
    row = conn.execute(
        """INSERT INTO invoices (document_id, vendor_name, vendor_key, invoice_number,
               invoice_date, due_date, po_number, currency, subtotal, tax, total,
               line_items, extracted, confidence, notes, issues, status)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (
            document_id, inv.vendor_name, vendor_key, inv.invoice_number,
            inv.invoice_date, inv.due_date, inv.po_number, inv.currency,
            inv.subtotal, inv.tax, inv.total,
            Jsonb([li.model_dump() for li in inv.line_items]),
            Jsonb(inv.model_dump()), Jsonb(inv.confidence.model_dump()), inv.notes,
            Jsonb([i.model_dump() for i in routed.issues]), routed.status.value,
        ),
    ).fetchone()
    log_event(conn, routed.status.value, document_id=document_id, invoice_id=row["id"],
              issues=[i.code for i in routed.issues])
    return row["id"]


def get_invoice(conn, invoice_id: int) -> dict | None:
    return conn.execute("SELECT * FROM invoices WHERE id = %s", (invoice_id,)).fetchone()


def list_invoices(conn, status: str | None = None, limit: int = 200) -> list[dict]:
    if status:
        return conn.execute(
            "SELECT * FROM invoices WHERE status = %s ORDER BY created_at LIMIT %s",
            (status, limit),
        ).fetchall()
    return conn.execute(
        "SELECT * FROM invoices ORDER BY created_at DESC LIMIT %s", (limit,)
    ).fetchall()


EDITABLE = ("vendor_name", "invoice_number", "invoice_date", "due_date", "po_number",
            "currency", "subtotal", "tax", "total")
MONEY_FIELDS = ("subtotal", "tax", "total")
DATE_FIELDS = ("invoice_date", "due_date")


def clean_corrections(corrections: dict) -> dict:
    """Keep only editable fields and coerce them; raises ValueError on bad input."""
    out = {}
    for k, v in corrections.items():
        if k not in EDITABLE:
            raise ValueError(f"{k} can't be edited")
        if v in (None, ""):
            out[k] = None
        elif k in MONEY_FIELDS:
            try:
                out[k] = Decimal(str(v).replace(",", "").strip())
            except InvalidOperation:
                raise ValueError(f"{k}: {v!r} is not an amount") from None
        elif k in DATE_FIELDS:
            out[k] = date.fromisoformat(str(v).strip()).isoformat()  # ValueError if bad
        else:
            out[k] = str(v).strip()
    if "vendor_name" in out:
        out["vendor_key"] = normalize_vendor(out["vendor_name"])
    return out


def review_invoice(conn, invoice_id: int, *, approve: bool, reviewer: str,
                   corrections: dict, note: str | None) -> dict | None:
    current = get_invoice(conn, invoice_id)
    if current is None or current["status"] != Status.NEEDS_REVIEW.value:
        return None
    changes = clean_corrections(corrections)
    sets = ", ".join(f"{k} = %s" for k in changes)
    status = Status.APPROVED.value if approve else Status.REJECTED.value
    conn.execute(
        f"""UPDATE invoices SET {sets + ',' if sets else ''} status = %s,
                reviewed_by = %s, reviewed_at = now(), review_note = %s WHERE id = %s""",
        (*changes.values(), status, reviewer, note, invoice_id),
    )
    log_event(conn, status, invoice_id=invoice_id, reviewer=reviewer,
              corrected_fields=sorted(k for k in changes if k != "vendor_key"))
    return get_invoice(conn, invoice_id)


def ready_to_export(conn) -> list[dict]:
    return conn.execute(
        """SELECT * FROM invoices WHERE status IN ('auto_approved', 'approved')
           ORDER BY created_at FOR UPDATE SKIP LOCKED"""
    ).fetchall()


def mark_exported(conn, invoice_id: int, ref: str) -> None:
    conn.execute(
        """UPDATE invoices SET status = 'exported', exported_at = now(), export_ref = %s
           WHERE id = %s""",
        (ref, invoice_id),
    )
    log_event(conn, "exported", invoice_id=invoice_id, ref=ref)


def issues_of(row: dict) -> list[Issue]:
    return [Issue(**i) for i in row["issues"]]
