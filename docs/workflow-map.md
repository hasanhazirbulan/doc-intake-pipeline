# Step 1: Map the manual workflow (fill this in with the client)

This pipeline is only worth building around a real workflow. Sit with the person who
does the work, watch them do it on real documents, and fill in this page **before**
writing any code. Their answers decide the config (`.env`), the vendor list, the
export columns and the review rules.

## Client

- Business type / size:
- Person doing the work (role, not name):
- Tool they enter data into (QuickBooks Online, Xero, a Google Sheet, ...):
- Permission to use anonymised numbers in a public write-up? yes / no

## Where documents arrive

| Channel | Share of volume | Formats | Notes |
|---|---|---|---|
| Email to a shared inbox | | PDF attachments, invoices in the body | |
| Paper, scanned or photographed | | | |
| Supplier portals / spreadsheets | | | |

Volume: ___ documents / week, ___ invoices / week (statements can hold several).

## The steps today (time them)

Watch at least 10 real invoices. Use a stopwatch, not their estimate.

| # | Step | Who | Minutes per invoice | What goes wrong |
|---|---|---|---|---|
| 1 | Find the invoice in email / paper pile | | | |
| 2 | Check it's not already entered | | | |
| 3 | Type vendor, number, dates, amounts | | | |
| 4 | Check the maths / match to PO | | | |
| 5 | File the original | | | |
| | **Total** | | **→ `MANUAL_MINUTES_PER_INVOICE`** | |

## Errors in the last 3 months

Ask for real examples, then check the books if they let you.

- Duplicate payments:
- Wrong amounts keyed in:
- Late fees from missed due dates:
- Invoices from unapproved suppliers:

## Fields they actually need

Tick what the accounting tool needs; everything else is noise.

- [ ] Supplier  - [ ] Invoice number  - [ ] Invoice date  - [ ] Due date
- [ ] PO number - [ ] Subtotal / tax / total  - [ ] Line items  - [ ] GL account / category

## Rules they apply in their head

These become checks in `app/validate.py` or settings in `.env`.

- Always look twice at invoices over: ___ (→ `REVIEW_AMOUNT_OVER`)
- Approved supplier list (→ `samples/known_vendors.txt` or your own file)
- Other:

## Definition of done

What does the client need to see to trust it? (e.g. "two weeks of parallel running
with no wrong amounts auto-approved")
