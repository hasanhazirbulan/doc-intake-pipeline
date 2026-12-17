from datetime import date

from app.models import FieldConfidence, Invoice, LineItem, Status
from app.validate import check, normalize_vendor, route

TODAY = date(2026, 12, 17)
SURE = FieldConfidence(vendor_name=0.99, invoice_number=0.99, invoice_date=0.99,
                       due_date=0.99, total=0.99)


def make(**kw) -> Invoice:
    base = dict(vendor_name="Harbor Produce Co.", invoice_number="HP-1",
                invoice_date="2026-12-10", due_date="2027-01-09", currency="USD",
                subtotal=100.0, tax=8.0, total=108.0,
                line_items=[LineItem(description="Lettuce", quantity=4, unit_price=25, amount=100)],
                confidence=SURE)
    base.update(kw)
    return Invoice(**base)


def codes(inv, **kw):
    args = dict(confidence_threshold=0.85, review_amount_over=5000,
                known_vendors={"harbor produce"}, today=TODAY)
    args.update(kw)
    return {i.code for i in check(inv, **args)}


def test_clean_invoice_is_auto_approved():
    inv = make()
    issues = check(inv, confidence_threshold=0.85, review_amount_over=5000,
                   known_vendors={"harbor produce"}, today=TODAY)
    assert issues == []
    assert route(inv, issues).status is Status.AUTO_APPROVED


def test_total_mismatch():
    assert "total_mismatch" in codes(make(total=180.0))


def test_line_items_must_add_up():
    inv = make(line_items=[LineItem(description="x", quantity=1, unit_price=90, amount=90)])
    assert "lines_mismatch" in codes(inv)


def test_line_math():
    inv = make(line_items=[LineItem(description="x", quantity=12, unit_price=2.75, amount=100)])
    assert "line_math" in codes(inv)


def test_missing_and_low_confidence():
    conf = SURE.model_copy(update={"total": 0.4})
    c = codes(make(invoice_number=None, confidence=conf))
    assert {"missing_field", "low_confidence"} <= c


def test_dates():
    assert "future_date" in codes(make(invoice_date="2027-03-01", due_date="2027-04-01"))
    assert "stale_date" in codes(make(invoice_date="2025-01-01", due_date="2025-02-01"))
    assert "due_before_issue" in codes(make(due_date="2026-12-01"))
    assert "bad_date" in codes(make(invoice_date="12/10/2026"))


def test_unknown_vendor_duplicate_and_threshold():
    assert "unknown_vendor" in codes(make(vendor_name="Sunfield Greens"))
    assert "duplicate" in codes(make(), is_duplicate=lambda v, n: (v, n) == ("harbor produce", "HP-1"))
    big = make(subtotal=9000, tax=0, total=9000,
               line_items=[LineItem(description="Oven", quantity=1, unit_price=9000, amount=9000)])
    assert "over_threshold" in codes(big)


def test_model_note_goes_to_review():
    assert "model_note" in codes(make(notes="Total looks handwritten"))


def test_normalize_vendor():
    assert normalize_vendor("Northside Dairy, LLC") == "northside dairy"
    assert normalize_vendor("  HARBOR   Produce Co. ") == "harbor produce"
