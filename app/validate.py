"""Deterministic checks that decide whether an extracted invoice can skip human review.

The model reports how sure it is; these rules check things that can be checked
without trusting the model at all (arithmetic, dates, duplicates, known suppliers).
Any issue sends the invoice to the review queue.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta

from app.models import Invoice, Issue, Routed, Status

MONEY_TOLERANCE = 0.02
REQUIRED = ("vendor_name", "invoice_number", "invoice_date", "total")


def normalize_vendor(name: str | None) -> str:
    if not name:
        return ""
    words = "".join(ch for ch in name.lower() if ch.isalnum() or ch == " ").split()
    while len(words) > 1 and words[-1] in {"inc", "llc", "ltd", "co", "corp", "company"}:
        words.pop()
    return " ".join(words)


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def check(
    inv: Invoice,
    *,
    confidence_threshold: float,
    review_amount_over: float,
    known_vendors: set[str],
    is_duplicate: Callable[[str, str], bool] = lambda vendor, number: False,
    today: date | None = None,
) -> list[Issue]:
    today = today or date.today()
    issues: list[Issue] = []

    for f in REQUIRED:
        if getattr(inv, f) in (None, ""):
            issues.append(Issue(code="missing_field", field=f, message=f"{f} not found"))

    for f, score in inv.confidence.model_dump().items():
        if score < confidence_threshold and getattr(inv, f) not in (None, ""):
            issues.append(Issue(
                code="low_confidence", field=f,
                message=f"model confidence {score:.2f} < {confidence_threshold:.2f}",
            ))

    inv_date = _parse_date(inv.invoice_date)
    due = _parse_date(inv.due_date)
    if inv.invoice_date and inv_date is None:
        issues.append(Issue(code="bad_date", field="invoice_date",
                            message=f"unparseable date {inv.invoice_date!r}"))
    if inv.due_date and due is None:
        issues.append(Issue(code="bad_date", field="due_date",
                            message=f"unparseable date {inv.due_date!r}"))
    if inv_date and inv_date > today + timedelta(days=1):
        issues.append(Issue(code="future_date", field="invoice_date",
                            message=f"invoice dated in the future ({inv_date})"))
    if inv_date and inv_date < today - timedelta(days=365):
        issues.append(Issue(code="stale_date", field="invoice_date",
                            message=f"invoice over a year old ({inv_date})"))
    if inv_date and due and due < inv_date:
        issues.append(Issue(code="due_before_issue", field="due_date",
                            message="due date is before invoice date"))

    if inv.subtotal is not None and inv.tax is not None and inv.total is not None:
        expected = round(inv.subtotal + inv.tax, 2)
        if abs(expected - inv.total) > MONEY_TOLERANCE:
            issues.append(Issue(
                code="total_mismatch", field="total",
                message=f"subtotal {inv.subtotal:,.2f} + tax {inv.tax:,.2f} = {expected:,.2f}, "
                        f"but the total says {inv.total:,.2f}",
            ))

    amounts = [li.amount for li in inv.line_items if li.amount is not None]
    if amounts and len(amounts) == len(inv.line_items):
        lines_sum = round(sum(amounts), 2)
        target = inv.subtotal if inv.subtotal is not None else inv.total
        if target is not None and abs(lines_sum - target) > MONEY_TOLERANCE:
            issues.append(Issue(
                code="lines_mismatch", field="subtotal",
                message=f"line items add up to {lines_sum:,.2f}, document says {target:,.2f}",
            ))
    for li in inv.line_items:
        if None not in (li.quantity, li.unit_price, li.amount):
            if abs(round(li.quantity * li.unit_price, 2) - li.amount) > MONEY_TOLERANCE:
                issues.append(Issue(
                    code="line_math", field="line_items",
                    message=f"{li.description}: {li.quantity:g} x {li.unit_price:,.2f} is "
                            f"{li.quantity * li.unit_price:,.2f}, not {li.amount:,.2f}",
                ))

    vendor_key = normalize_vendor(inv.vendor_name)
    if vendor_key and known_vendors and vendor_key not in known_vendors:
        issues.append(Issue(code="unknown_vendor", field="vendor_name",
                            message=f"{inv.vendor_name!r} is not on the supplier list"))

    if vendor_key and inv.invoice_number and is_duplicate(vendor_key, inv.invoice_number):
        issues.append(Issue(code="duplicate", field="invoice_number",
                            message=f"invoice {inv.invoice_number} from this supplier "
                                    "was already received"))

    if inv.total is not None and abs(inv.total) > review_amount_over:
        issues.append(Issue(code="over_threshold", field="total",
                            message=f"total {inv.total} is over the "
                                    f"{review_amount_over:.0f} review limit"))

    if inv.notes:
        issues.append(Issue(code="model_note", message=inv.notes))

    return issues


def route(inv: Invoice, issues: list[Issue]) -> Routed:
    status = Status.NEEDS_REVIEW if issues else Status.AUTO_APPROVED
    return Routed(invoice=inv, issues=issues, status=status)
