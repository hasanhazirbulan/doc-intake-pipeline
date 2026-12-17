# Case study: invoice intake for [client type]

> **Template.** Replace every `[bracket]` with what you measured. Keep the numbers honest:
> say which are measured and which are estimates, and how long the trial ran.
> `python scripts/report.py` prints the measured results table to paste in below.

## The problem

[One paragraph in the client's words. Who does the work, how many documents a week,
where they come from, what it costs them.]

## Before

From timing [N] real invoices with [role] on [date] (see `docs/workflow-map.md`):

| | Before |
|---|---|
| Invoices per week | [ ] |
| Minutes per invoice (timed) | [ ] |
| Hours per week on data entry | [ ] |
| Errors found in the last 3 months | [duplicates, wrong amounts, late fees...] |

## What I built

- Pulls documents from [their invoices@ mailbox / a shared folder]: PDFs, scans,
  emails and supplier spreadsheets.
- Claude extracts the [fields they need] with a confidence score per field.
- Deterministic checks (arithmetic, dates, duplicates, approved suppliers, amount
  limit) decide what is safe to auto-approve. Everything else goes to a Retool review
  queue with the original document side by side.
- Approved invoices go to [QuickBooks bill import / their Google Sheet / ...].

[Screenshot of the review queue]

## After

[Trial period: dates, number of documents.]

[Paste the output of `python scripts/report.py` here.]

| | Before | After |
|---|---|---|
| Hours per week | [ ] | [ ] |
| Invoices touched by a person | 100% | [ ]% |
| Duplicates caught | [ ] | [ ] |
| Arithmetic / keying errors caught | [ ] | [ ] |
| Auto-approved invoices later found wrong | n/a | [ ] |

## What I learned

- [What the messy documents actually looked like vs. what you expected]
- [A rule the client applied in their head that you had to encode]
- [Where you set the confidence threshold and why]

## What's next

- [e.g. match invoices to POs, push straight to the accounting API instead of CSV]
