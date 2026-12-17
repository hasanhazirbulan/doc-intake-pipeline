"""Generate a messy demo inbox plus an answer key.

All suppliers are fictional. The set mirrors what a small business's AP inbox really
looks like: clean PDFs, a crooked "scan", invoices pasted into email bodies, PDFs
attached to chatty emails, a supplier statement spreadsheet, a resent duplicate,
a credit note, a newsletter, and a few planted errors the pipeline must catch.

    python scripts/make_samples.py            # writes samples/inbox/ and samples/answer_key.json
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from email.message import EmailMessage
from io import BytesIO
from pathlib import Path

from openpyxl import Workbook
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent / "samples"
INBOX = ROOT / "inbox"
TODAY = date.today()


def d(days_ago: int) -> date:
    return TODAY - timedelta(days=days_ago)


VENDORS = {
    "harbor": ("Harbor Produce Co.", "112 Wharf Rd, Port Alden"),
    "bluepeak": ("Bluepeak Linen Services", "9 Mill St, Eastvale"),
    "northside": ("Northside Dairy LLC", "40 County Line Rd, Greenfield"),
    "kettle": ("Copper Kettle Coffee Roasters", "77 Ember Ave, Port Alden"),
    "delmar": ("Delmar Restaurant Supply", "2200 Industrial Pkwy, Westbrook"),
}


def pdf_invoice(*, vendor, number, issued, due, lines, tax, total=None, po=None,
                title="INVOICE", scan=False) -> tuple[bytes, float, float]:
    """Draw a one-page invoice. `total` overrides the printed total (to plant errors)."""
    name, addr = VENDORS[vendor]
    subtotal = round(sum(q * p for _, q, p in lines), 2)
    printed_total = total if total is not None else round(subtotal + tax, 2)
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    if scan:  # crooked, greyish, like a phone photo of a paper invoice
        c.setFillGray(0.93)
        c.rect(0, 0, 700, 900, fill=1, stroke=0)
        c.translate(30, -20)
        c.rotate(2.2)
        c.setFillGray(0.25)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(50, 740, name)
    c.setFont("Helvetica", 10)
    c.drawString(50, 725, addr)
    c.setFont("Helvetica-Bold", 22)
    c.drawRightString(560, 740, title)
    c.setFont("Helvetica", 10)
    y = 700
    for label, value in [("No.", number), ("Date", issued.strftime("%b %d, %Y")),
                         ("Due", due.strftime("%b %d, %Y") if due else "On receipt")] + (
                        [("PO", po)] if po else []):
        c.drawRightString(480, y, label)
        c.drawRightString(560, y, value)
        y -= 14
    c.drawString(50, 690, "Bill to: Corner Table Bistro, 18 Main St")
    y = 620
    c.setFont("Helvetica-Bold", 10)
    for x, h in [(50, "Description"), (330, "Qty"), (400, "Unit"), (500, "Amount")]:
        c.drawString(x, y, h)
    c.setFont("Helvetica", 10)
    for desc, qty, price in lines:
        y -= 16
        c.drawString(50, y, desc)
        c.drawString(330, y, f"{qty:g}")
        c.drawString(400, y, f"{price:,.2f}")
        c.drawRightString(560, y, f"{qty * price:,.2f}")
    y -= 30
    for label, value in [("Subtotal", subtotal), ("Tax", tax), ("TOTAL DUE", printed_total)]:
        c.drawRightString(480, y, label)
        c.drawRightString(560, y, f"${value:,.2f}")
        y -= 14
    c.drawString(50, 120, "Thank you for your business. Late payments subject to 1.5%/mo.")
    c.save()
    return buf.getvalue(), subtotal, printed_total


def email(*, sender, subject, body, sent: date, attachments=()) -> bytes:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = "invoices@cornertable.example"
    msg["Subject"] = subject
    msg["Date"] = sent.strftime("%a, %d %b %Y 09:14:00 -0500")
    msg.set_content(body)
    for name, data, maintype, subtype in attachments:
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
    return msg.as_bytes()


def main() -> None:
    INBOX.mkdir(parents=True, exist_ok=True)
    for old in INBOX.iterdir():
        old.unlink()
    key: list[dict] = []

    def save(name, data, invoices, expect_issues=(), note=""):
        (INBOX / name).write_bytes(data)
        key.append({"file": name, "invoices": invoices,
                    "expect_issues": sorted(expect_issues), "note": note})

    def inv(vendor, number, issued, total, **printed):
        # `printed` holds extra values exactly as they appear on the document (used by
        # the stub extractor so the demo reproduces the planted arithmetic errors).
        return {"vendor_name": VENDORS[vendor][0], "invoice_number": number,
                "invoice_date": issued.isoformat(), "total": total, **printed}

    # 01: clean PDF, should sail through
    data, _, t = pdf_invoice(vendor="harbor", number="HP-20417", issued=d(6), due=d(-24),
                             lines=[("Romaine hearts, case", 4, 38.50),
                                    ("Heirloom tomatoes, flat", 3, 42.00),
                                    ("Lemons, 115ct", 2, 51.25)], tax=0.0)
    save("01_harbor_HP-20417.pdf", data, [inv("harbor", "HP-20417", d(6), t)],
         note="clean PDF")

    # 02: printed total doesn't match subtotal + tax
    data, _, t = pdf_invoice(vendor="delmar", number="DRS-88213", issued=d(9), due=d(-21),
                             lines=[("Sheet pans, half size", 12, 14.95),
                                    ("Deli containers 32oz (240)", 2, 61.80)],
                             tax=22.41, total=352.41)  # true total 325.41, digits transposed
    save("02_delmar_DRS-88213.pdf", data, [inv("delmar", "DRS-88213", d(9), t, subtotal=303.0, tax=22.41)],
         expect_issues={"total_mismatch"}, note="planted arithmetic error")

    # 03: crooked phone-scan look, PO number
    data, _, t = pdf_invoice(vendor="kettle", number="CK-1193", issued=d(4), due=d(-10),
                             lines=[("House espresso blend 5lb", 6, 62.00),
                                    ("Decaf Colombia 5lb", 1, 66.00)],
                             tax=0.0, po="PO-3381", scan=True)
    save("03_scan_copper_kettle.pdf", data, [inv("kettle", "CK-1193", d(4), t)],
         note="skewed scan")

    # 04: invoice typed into an email body, no attachment
    body = (f"Hi team,\n\nPlease find this week's linen invoice below.\n\n"
            f"Invoice #: BL-55102\nInvoice date: {d(3):%m/%d/%Y}\nDue: net 15\n\n"
            "Napkins, white (200)    2 x 34.00 = 68.00\n"
            "Chef coats laundered    14 x 3.25 = 45.50\n"
            "Bar towels (100)        1 x 29.00 = 29.00\n"
            "Subtotal 142.50\nTax 11.76\nTotal 154.26\n\nThanks!\nDana\nBluepeak Linen Services")
    save("04_email_body_bluepeak.eml",
         email(sender="billing@bluepeak.example", subject="Invoice BL-55102",
               body=body, sent=d(3)),
         [inv("bluepeak", "BL-55102", d(3), 154.26)],
         note="invoice in email body")

    # 05: PDF attached to a chatty email, line item maths wrong on the PDF
    pdf, _, t = pdf_invoice(vendor="harbor", number="HP-20488", issued=d(2), due=d(-28),
                            lines=[("Russet potatoes 50lb", 3, 27.40),
                                   ("Yellow onions 50lb", 2, 31.10)], tax=0.0)
    save("05_email_with_pdf_harbor.eml",
         email(sender="ar@harborproduce.example",
               subject="Fwd: your order + invoice",
               body="Morning! Delivery is on the truck for Thursday. Invoice attached.\n"
                    "Also we'll have ramps in next week if you want some.\n-- Sal",
               sent=d(2), attachments=[("HP-20488.pdf", pdf, "application", "pdf")]),
         [inv("harbor", "HP-20488", d(2), t)], note="PDF attachment + chatter")

    # 06: the supplier resends invoice 01 a week later (different email, same invoice)
    pdf, _, t = pdf_invoice(vendor="harbor", number="HP-20417", issued=d(6), due=d(-24),
                            lines=[("Romaine hearts, case", 4, 38.50),
                                   ("Heirloom tomatoes, flat", 3, 42.00),
                                   ("Lemons, 115ct", 2, 51.25)], tax=0.0)
    save("06_resent_duplicate_harbor.eml",
         email(sender="ar@harborproduce.example", subject="REMINDER: HP-20417",
               body="Friendly reminder, copy of invoice attached.", sent=d(1),
               attachments=[("HP-20417 copy.pdf", pdf, "application", "pdf")]),
         [inv("harbor", "HP-20417", d(6), t)], expect_issues={"duplicate"},
         note="resent duplicate of 01")

    # 07: monthly statement spreadsheet listing several invoices, messy layout
    wb = Workbook()
    ws = wb.active
    ws.title = "Statement"
    ws.append(["NORTHSIDE DAIRY LLC - ACCOUNT STATEMENT"])
    ws.append(["Customer:", "Corner Table Bistro", None, "Acct", "CT-0042"])
    ws.append([])
    ws.append(["Inv No", "Inv Date", "Description", "Amt", "Tax", "Inv Total"])
    rows = [("ND-7781", d(20), "Milk/cream standing order wk 1", 212.40, 0.0),
            ("ND-7802", d(13), "Milk/cream standing order wk 2", 198.75, 0.0),
            ("ND-7826", d(6), "Milk/cream + butter 36lb", 341.10, 0.0)]
    for num, dt, desc, amt, tax in rows:
        ws.append([num, dt.strftime("%d-%b-%y"), desc, amt, tax, round(amt + tax, 2)])
    ws.append([])
    ws.append(["", "", "BALANCE DUE", "", "", round(sum(r[3] for r in rows), 2)])
    buf = BytesIO()
    wb.save(buf)
    save("07_statement_northside.xlsx", buf.getvalue(),
         [inv("northside", n, dt, round(a + tx, 2)) for n, dt, _, a, tx in rows],
         note="spreadsheet with 3 invoices")

    # 08: CSV export from a supplier that isn't on the approved list
    csv_text = ("invoice,date,vendor,item,qty,price,line_total\n"
                f"SFG-301,{d(5).isoformat()},Sunfield Greens,Microgreens mix,6,18.00,108.00\n"
                f"SFG-301,{d(5).isoformat()},Sunfield Greens,Edible flowers,2,22.50,45.00\n")
    save("08_unknown_vendor.csv", csv_text.encode(),
         [{"vendor_name": "Sunfield Greens", "invoice_number": "SFG-301",
           "invoice_date": d(5).isoformat(), "total": 153.00}],
         expect_issues={"unknown_vendor"}, note="new supplier not on list")

    # 09: newsletter, not an invoice
    save("09_newsletter.eml",
         email(sender="news@delmarsupply.example", subject="Holiday deals inside!",
               body="Save 20% on all smallwares through Friday. Use code FEAST20.",
               sent=d(1)),
         [], note="not an invoice")

    # 10: big equipment invoice over the review limit
    data, _, t = pdf_invoice(vendor="delmar", number="DRS-88390", issued=d(1), due=d(-29),
                             lines=[("Combi oven, 6-pan, installed", 1, 8950.00)],
                             tax=738.38)
    save("10_delmar_equipment.pdf", data, [inv("delmar", "DRS-88390", d(1), t)],
         expect_issues={"over_threshold"}, note="large amount")

    # 11: credit note
    data, _, _ = pdf_invoice(vendor="kettle", number="CN-0087", issued=d(2), due=None,
                             lines=[("Credit: damaged bag returned", 1, 62.00)],
                             tax=0.0, title="CREDIT NOTE")
    save("11_credit_note_kettle.pdf", data, [inv("kettle", "CN-0087", d(2), -62.00)],
         note="credit note, negative total")

    # 12: line item where qty x price != amount (supplier typo)
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, 740, "Bluepeak Linen Services")
    c.setFont("Helvetica", 10)
    for i, line in enumerate([
        "Invoice BL-55160", f"Date: {d(1).isoformat()}", "Terms: Net 15", "",
        "Aprons, bistro black      10 @ 4.10    = 41.00",
        "Tablecloths 54x54         12 @ 2.75    = 36.00",
        "", "Subtotal: 77.00", "Tax: 6.35", "Total: 83.35",
    ]):
        c.drawString(50, 700 - i * 15, line)
    c.save()
    save("12_line_math_bluepeak.pdf", buf.getvalue(),
         [inv("bluepeak", "BL-55160", d(1), 83.35, subtotal=77.0, tax=6.35, line_items=[
             {"description": "Aprons, bistro black", "quantity": 10, "unit_price": 4.10,
              "amount": 41.00},
             {"description": "Tablecloths 54x54", "quantity": 12, "unit_price": 2.75,
              "amount": 36.00}])],
         expect_issues={"line_math"},
         note="12 x 2.75 is 33.00, not 36.00")

    (ROOT / "answer_key.json").write_text(json.dumps(key, indent=2))
    (ROOT / "known_vendors.txt").write_text(
        "# Approved suppliers (one per line). Anyone else goes to review.\n"
        + "\n".join(v[0] for v in VENDORS.values()) + "\n")
    print(f"wrote {len(key)} files to {INBOX} and answer_key.json")


if __name__ == "__main__":
    main()
