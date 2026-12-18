# Inbox to Ledger · Document Intake Pipeline

[![Intake CI](https://github.com/hasanhazirbulan/doc-intake-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/hasanhazirbulan/doc-intake-pipeline/actions/workflows/ci.yml)
**Python · Claude API · FastAPI · PostgreSQL 16 · Docker · Retool**

Small businesses get supplier invoices as PDFs, phone scans, emails and spreadsheets, and someone types every one into the books. I built this pipeline to answer two questions. Can Claude do the reading while plain code decides what is safe to book? And when something isn't safe, can a person fix it in seconds instead of re-typing it?

![Animated replay: 12 messy documents arrive, 13 invoices are extracted, 8 pass every check and go to the bills CSV, 5 are flagged with a reason and wait for review](docs/media/pipeline-replay.gif)

*Illustrated replay of the demo run that [CI](.github/workflows/ci.yml) checks on every push ([check_demo.py](scripts/check_demo.py)). The frames are drawn from that run's database. In this run, extraction is replayed from the answer key, so the GIF shows the checks, routing and export, not Claude's accuracy. [`scripts/eval.py`](#measure-it) measures that.*

| Document in the demo inbox | What makes it messy | Outcome |
| --- | --- | --- |
| `01` Harbor Produce PDF | nothing, the control case | auto-approved |
| `02` Delmar Supply PDF | total printed as 352.41, should be 325.41 | **flagged** `total_mismatch` |
| `03` Copper Kettle "scan" | skewed, grey, PO number | auto-approved |
| `04` Bluepeak email | invoice typed into the email body | auto-approved |
| `05` Harbor email + PDF | chatty email, invoice attached | auto-approved |
| `06` Harbor "reminder" | the same invoice as `01`, sent again | **flagged** `duplicate` |
| `07` Northside statement `.xlsx` | 3 invoices in one spreadsheet | 3 × auto-approved |
| `08` Sunfield Greens `.csv` | supplier isn't on the approved list | **flagged** `unknown_vendor` |
| `09` Delmar newsletter | not an invoice at all | skipped |
| `10` Delmar combi oven PDF | $9,688.38 | **flagged** `over_threshold` |
| `11` Copper Kettle credit note | negative total | auto-approved |
| `12` Bluepeak PDF | 12 × 2.75 printed as 36.00 | **flagged** `line_math` |

[See the review queue](#fix-a-flagged-invoice) · [Run it](#run-it) · [How I built it](#how-i-built-it) · [Measure it](#measure-it) · [Use it with a real client](#use-it-with-a-real-client) · [Customize it](#what-you-can-change) · [Roadmap](#what-id-improve-next)

**Scope:** supplier invoices for one business, USD amounts, export as a bills import CSV or a webhook. There are no user accounts on the API or the review page. Keep it on localhost or behind your own auth.

## Project retrospective

**Problem.** AP teams retype invoices and must catch arithmetic errors and duplicates.

**Engineering decision & trade-off.** Separate model extraction from deterministic validations and human review.

**What changed / evidence.** Answer-key replay: 12 documents, 13 invoices, 8 passed and 5 flagged. Not a Claude accuracy or customer savings claim.

**What I would do differently today.** Use blind holdout extraction and measure wrong-field auto-approvals and reviewer time; add PO matching.


## Fix a flagged invoice

![Recording of the review page: the reviewer opens the Delmar invoice flagged for a total mismatch, sees the original PDF next to the fields, types the correct total 325.41, approves it, then opens the Bluepeak invoice flagged for line math](docs/media/review-demo.gif)

*Recorded in headless Chrome against the demo run with [record_review_demo.py](scripts/record_review_demo.py).*

The reviewer sees why the invoice was flagged, the fields with the problem highlighted, and the original document. They fix the total and approve. The invoice joins the next export, and the correction is logged next to what the model originally read.

## Run it

### Without an API key

`EXTRACTOR=stub` replays the demo answer key instead of calling Claude, so you can click through everything for free.

```sh
cp .env.example .env && sed -i '' 's/^EXTRACTOR=claude/EXTRACTOR=stub/' .env   # GNU sed: drop the ''
python3 scripts/make_samples.py      # optional: the inbox is committed; this refreshes its dates
docker compose up --build -d --wait
cp samples/inbox/* inbox/            # the worker picks them up within 15 s
open http://localhost:8000/review    # review queue
curl -s localhost:8000/metrics | jq  # numbers for the write-up
ls exports/                          # bills-YYYYmmdd-HHMMSS.csv
```

### With Claude

Put your key in `.env` as `ANTHROPIC_API_KEY` and set `EXTRACTOR=claude`, then restart the worker. Each document is one request to `claude-opus-5-5`.

| Request | What it does |
| --- | --- |
| `POST /documents` | upload a file (multipart field `file`); the same bytes twice are stored once |
| `GET /documents`, `GET /documents/{id}/file` | list documents, open an original |
| `GET /invoices?status=needs_review` | the review queue |
| `POST /invoices/{id}/review` | `{"approve": true, "reviewer": "Sam", "corrections": {"total": "325.41"}}` |
| `POST /export` | send approved invoices through the configured connectors |
| `GET /metrics` | measured numbers for the before/after write-up |

A bad correction like `"12O.00"` returns 422. Reviewing an invoice twice returns 409.

## How I built it

```mermaid
flowchart LR
    M[AP mailbox<br/>IMAP] --> I
    F[Shared folder] --> I
    U[Upload API] --> I
    I[Ingest<br/>SHA-256 dedupe] --> L[Load<br/>PDF · image · .eml · xlsx · csv]
    L --> X[Claude<br/>JSON schema +<br/>per-field confidence]
    X --> V{Checks in code}
    V -->|no issues| A[Auto-approved]
    V -->|any issue| R[Review queue]
    R -->|approve or fix| A2[Approved]
    R -->|reject| RJ[Rejected]
    A --> E[Bills CSV · webhook]
    A2 --> E
```

### 1. Read everything into one shape

Documents arrive in five forms, so the [loaders](app/ingest/loaders.py) turn each into parts Claude can read. A PDF or photo goes in as-is. An email becomes its headers and body plus one part per attachment, so an invoice can be in either place. A spreadsheet becomes CSV text, sheet by sheet. Calendar invites and other attachments it can't read are noted in the email part instead of being dropped silently.

### 2. Ask Claude for a schema, not prose

The [extractor](app/extract.py) sends all parts in one request and uses structured outputs (`output_config.format`) with a JSON schema. Every reply parses, and Pydantic validates it again anyway. One schema covers a single invoice, a credit note, a statement with several invoices, and "this isn't an invoice". The prompt tells Claude to copy what is printed and never fix the maths, and to give an honest confidence per field. If a safety classifier ever declines, the API's refusal fallback retries the request on another model instead of failing the document.

### 3. Let code decide what is safe

The model reads; it doesn't approve. [validate.py](app/validate.py) runs checks that don't depend on trusting it. Any issue sends the invoice to review with a sentence a bookkeeper can act on.

| Check | Catches |
| --- | --- |
| `total_mismatch`, `lines_mismatch`, `line_math` | subtotal + tax ≠ total, lines don't add up, qty × price ≠ amount |
| `duplicate` | this supplier + invoice number was already received, including twice in one statement |
| `unknown_vendor` | a supplier that isn't on the approved list |
| `bad_date`, `future_date`, `stale_date`, `due_before_issue` | impossible or suspicious dates |
| `missing_field`, `low_confidence` | a field Claude couldn't find or wasn't sure of |
| `over_threshold` | an amount big enough that a person should always look |
| `model_note` | Claude saw something odd, such as a handwritten total or two invoice numbers |

### 4. Keep a paper trail

Postgres keeps the original file, what Claude read, what the reviewer changed, and an append-only event log. The [schema](db/schema.sql) never overwrites the model's output, so the before/after report can count exactly which fields people had to fix.

```mermaid
erDiagram
    DOCUMENTS ||--o{ INVOICES : contains
    DOCUMENTS ||--o{ EVENTS : logs
    INVOICES ||--o{ EVENTS : logs
    DOCUMENTS {
        bigint id PK
        text sha256 UK
        bytea content
        text status
        int processing_ms
    }
    INVOICES {
        bigint id PK
        text vendor_key
        text invoice_number
        numeric total
        jsonb extracted
        jsonb issues
        text status
        text reviewed_by
    }
    EVENTS {
        bigint id PK
        text kind
        jsonb detail
        timestamptz at
    }
```

### 5. Hand off to the tool they already use

Approved invoices leave through [connectors](app/connectors/). The CSV follows QuickBooks Online's bill import layout, one row per line item plus tax. If a reviewer changed the subtotal so the lines no longer add up, it books one line for the total instead. The webhook posts JSON to Zapier, Make, or a Google Sheet through Apps Script. An invoice is marked exported only when every configured connector has taken it.

## Measure it

```sh
python -m pytest                 # 15 unit tests: checks, loaders, CSV, corrections. No key, no database
python scripts/check_demo.py     # after a stub run: asserts every outcome in the table above
python scripts/eval.py           # real extraction on the 12 samples, scored against the answer key
python scripts/report.py         # Markdown results table from the database, for the case study
```

`eval.py` reports field accuracy, which planted problems were caught, and the number a client cares about most: **invoices auto-approved with a wrong field**. It calls the API once per sample.

## Use it with a real client

The demo suppliers are fictional. The pipeline is built for a real engagement:

1. **Map the manual workflow** with the person who does it, and time them on real invoices: [docs/workflow-map.md](docs/workflow-map.md).
2. **Pull in their documents:** point `IMAP_*` at their AP mailbox or drop files in `inbox/`, and put their supplier list in `KNOWN_VENDORS_FILE`.
3. **Run in parallel** with the manual process. Raise `CONFIDENCE_THRESHOLD` until nothing wrong gets auto-approved.
4. **Connect the output** to their accounting tool and set up the Retool queue: [docs/retool.md](docs/retool.md).
5. **Write up before and after** from measured numbers: [CASE_STUDY.md](CASE_STUDY.md).

Client documents hold names, addresses and bank details. `inbox/` and `exports/` are git-ignored. Get written permission before publishing any numbers.

## What you can change

| Goal | Where to edit | What to check |
| --- | --- | --- |
| Send more or fewer invoices to review | `CONFIDENCE_THRESHOLD`, `REVIEW_AMOUNT_OVER` in `.env` | Re-run `eval.py`. Auto-approved-with-a-wrong-field must stay at 0. |
| Add a business rule | [app/validate.py](app/validate.py) | Add a test in [tests/test_validate.py](tests/test_validate.py). Any new issue code routes to review. |
| Export somewhere else | [app/connectors/](app/connectors/) | One function: rows in, `{invoice_id: reference}` out. Register it in `CONNECTORS`. |
| Match the client's import template | `COLUMNS` in [csv_bills.py](app/connectors/csv_bills.py) | Import one file into a sandbox company before going live. |
| Extract more fields | `Invoice` in [models.py](app/models.py), `INVOICE_SCHEMA` in [extract.py](app/extract.py) | Keep the two in step. Every property in the schema must be `required`. |
| Change model or effort | `CLAUDE_MODEL`, `CLAUDE_EFFORT` | Compare `eval.py` runs before switching. |

## What I'd improve next

1. **Match invoices to purchase orders** so a price change gets flagged before it's paid.
2. **Post straight to the accounting API** (QuickBooks or Xero) instead of a CSV, with the bill ID stored as the export reference.
3. **Learn the GL account per supplier** from approved history instead of one default account.
4. **Track reviewer time** in the review UI, so hours saved is measured rather than estimated from a timed baseline.

<details>
<summary>Project layout</summary>

```
app/
  ingest/loaders.py    PDF / image / .eml (body + attachments) / xlsx / csv → parts
  ingest/imap.py       pull unread mail from the AP mailbox
  extract.py           Claude request, JSON schema, refusal fallback
  stub.py              answer-key replay for demos and CI (EXTRACTOR=stub)
  validate.py          checks + routing
  pipeline.py          ingest → extract → validate → store → export
  connectors/          csv_bills.py (QuickBooks layout), webhook.py
  api.py, review.html  FastAPI + review page
  worker.py            polling loop: folder, IMAP, queue, export
  metrics.py           before/after numbers from the audit trail
db/schema.sql          documents, invoices, events, review_queue view
scripts/               make_samples, eval, report, check_demo, make_hero_gif, record_review_demo
docs/                  workflow-map.md, retool.md, media/
```

</details>
