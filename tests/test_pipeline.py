"""Loaders, the core pipeline with a fake extractor, and the CSV connector."""

import csv
from decimal import Decimal
from email.message import EmailMessage
from io import BytesIO

import pytest
from openpyxl import Workbook

from app import pipeline
from app.connectors import csv_bills
from app.db import clean_corrections
from app.ingest.loaders import UnsupportedFile, load
from app.models import Extraction, FieldConfidence, Invoice, Status

SURE = FieldConfidence(vendor_name=0.99, invoice_number=0.99, invoice_date=0.99,
                       due_date=0.99, total=0.99)


def test_email_with_attachment_becomes_two_parts():
    msg = EmailMessage()
    msg["From"] = "ar@supplier.example"
    msg["Subject"] = "Invoice"
    msg.set_content("Invoice attached")
    msg.add_attachment(b"%PDF-1.4 fake", maintype="application", subtype="pdf",
                       filename="inv.pdf")
    msg.add_attachment(b"BEGIN:VCALENDAR", maintype="text", subtype="calendar",
                       filename="meeting.ics")
    parts = load("mail.eml", msg.as_bytes())
    assert [p.kind for p in parts] == ["text", "pdf"]
    assert "Subject: Invoice" in parts[0].text
    assert "skipped attachment: meeting.ics" in parts[0].text


def test_xlsx_becomes_csv_text():
    wb = Workbook()
    wb.active.append(["Inv No", "Total"])
    wb.active.append(["ND-1", 12.5])
    buf = BytesIO()
    wb.save(buf)
    [part] = load("statement.xlsx", buf.getvalue())
    assert "Inv No,Total" in part.text and "ND-1,12.5" in part.text


def test_unsupported_file():
    with pytest.raises(UnsupportedFile):
        load("contract.docx", b"")


def fake_extractor(invoices):
    return lambda parts: Extraction(document_kind="statement", invoices=invoices)


def test_duplicate_inside_one_document_is_caught():
    inv = Invoice(vendor_name="Harbor Produce Co.", invoice_number="HP-1",
                  invoice_date=None, total=10.0, confidence=SURE)
    _, routed = pipeline.extract_and_route(
        "x.txt", b"", fake_extractor([inv, inv]),
        vendors={"harbor produce"}, is_duplicate=lambda v, n: False)
    assert "duplicate" not in {i.code for i in routed[0].issues}
    assert "duplicate" in {i.code for i in routed[1].issues}
    assert all(r.status is Status.NEEDS_REVIEW for r in routed)  # date missing too


def test_csv_export(tmp_path, monkeypatch):
    monkeypatch.setattr(csv_bills.settings, "export_dir", tmp_path)
    rows = [{"id": 1, "invoice_number": "HP-1", "vendor_name": "Harbor", "invoice_date": "2026-12-01",
             "due_date": None, "po_number": "PO-9", "currency": "USD",
             "subtotal": Decimal("100"), "tax": Decimal("8"), "total": Decimal("108"),
             "line_items": [{"description": "Lettuce", "amount": 100.0}]},
            {"id": 2, "invoice_number": "X-2", "vendor_name": "Other", "invoice_date": "2026-12-02",
             "due_date": "2026-12-30", "po_number": None, "currency": "USD",
             "subtotal": Decimal("50"), "tax": Decimal("0"), "total": Decimal("50"),
             "line_items": [{"description": "Stale line", "amount": 70.0}]}]
    refs = csv_bills.export_csv(rows)
    assert set(refs) == {1, 2}
    [out] = list(tmp_path.iterdir())
    lines = list(csv.DictReader(out.open()))
    assert [(r["Bill No"], r["Line Description"], r["Line Amount"]) for r in lines] == [
        ("HP-1", "Lettuce", "100.00"), ("HP-1", "Sales tax", "8.00"),
        ("X-2", "Invoice total", "50.00"),  # lines no longer add up -> book the total
    ]
    assert lines[0]["Memo"] == "PO PO-9"


def test_clean_corrections():
    out = clean_corrections({"total": "1,234.50", "invoice_date": "2026-12-01",
                             "vendor_name": "Harbor Produce Co.", "po_number": ""})
    assert out == {"total": Decimal("1234.50"), "invoice_date": "2026-12-01",
                   "vendor_name": "Harbor Produce Co.", "vendor_key": "harbor produce",
                   "po_number": None}
    for bad in ({"total": "12O"}, {"invoice_date": "12/01/2026"}, {"status": "approved"}):
        with pytest.raises(ValueError):
            clean_corrections(bad)
