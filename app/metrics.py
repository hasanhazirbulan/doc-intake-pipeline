"""Numbers for the before/after write-up, computed from the database.

Measured: volumes, routing, issues caught, reviewer corrections, processing time.
Estimated: hours saved, which multiplies volumes by the per-invoice minutes you timed
with the client (MANUAL_MINUTES_PER_INVOICE, REVIEW_MINUTES_PER_INVOICE).
"""

from __future__ import annotations

from collections import Counter
from decimal import Decimal
from statistics import median

from app import db
from app.config import settings
from app.db import EDITABLE


def _differs(a, b) -> bool:
    if isinstance(a, (int, float, Decimal)) or isinstance(b, (int, float, Decimal)):
        try:
            return abs(float(a) - float(b)) > 0.005
        except (TypeError, ValueError):
            return a != b
    return (a or None) != (b or None)


def summary() -> dict:
    with db.connect() as conn:
        docs = conn.execute(
            "SELECT source_type, status, processing_ms FROM documents"
        ).fetchall()
        invoices = conn.execute(
            "SELECT status, issues, extracted, reviewed_at, created_at, "
            + ", ".join(EDITABLE) + " FROM invoices"
        ).fetchall()
        first_route = conn.execute(
            """SELECT kind, count(*) AS n FROM events
               WHERE kind IN ('auto_approved', 'needs_review') GROUP BY kind"""
        ).fetchall()

    routed = {r["kind"]: r["n"] for r in first_route}
    auto, review = routed.get("auto_approved", 0), routed.get("needs_review", 0)
    n_inv = auto + review

    issue_counts = Counter(i["code"] for inv in invoices for i in inv["issues"])

    reviewed = [i for i in invoices if i["reviewed_at"] is not None]
    corrected_fields = Counter()
    for inv in reviewed:
        for f in EDITABLE:
            if _differs(inv["extracted"].get(f), inv[f]):
                corrected_fields[f] += 1
    rejected = sum(i["status"] == "rejected" for i in invoices)
    review_waits = [(i["reviewed_at"] - i["created_at"]).total_seconds() / 3600
                    for i in reviewed]

    ms = [d["processing_ms"] for d in docs if d["processing_ms"] is not None]

    manual_hours = n_inv * settings.manual_minutes_per_invoice / 60
    pipeline_hours = review * settings.review_minutes_per_invoice / 60

    return {
        "documents": {
            "received": len(docs),
            "by_type": dict(Counter(d["source_type"] for d in docs)),
            "failed": sum(d["status"] == "failed" for d in docs),
            "not_invoices": sum(d["status"] == "ignored" for d in docs),
            "median_processing_seconds": round(median(ms) / 1000, 1) if ms else None,
        },
        "invoices": {
            "extracted": n_inv,
            "auto_approved": auto,
            "sent_to_review": review,
            "auto_approved_rate": round(auto / n_inv, 3) if n_inv else None,
            "reviewed": len(reviewed),
            "rejected_in_review": rejected,
            "invoices_with_corrections": sum(
                any(_differs(i["extracted"].get(f), i[f]) for f in EDITABLE)
                for i in reviewed
            ),
            "corrected_fields": dict(corrected_fields),
            "median_hours_in_review_queue": round(median(review_waits), 1) if review_waits else None,
            "exported": sum(i["status"] == "exported" for i in invoices),
        },
        "issues_caught": dict(issue_counts.most_common()),
        "time": {
            "assumed_manual_minutes_per_invoice": settings.manual_minutes_per_invoice,
            "assumed_review_minutes_per_invoice": settings.review_minutes_per_invoice,
            "manual_hours_for_this_volume": round(manual_hours, 1),
            "hours_with_pipeline": round(pipeline_hours, 1),
            "estimated_hours_saved": round(manual_hours - pipeline_hours, 1),
        },
    }
