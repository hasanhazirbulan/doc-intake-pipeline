-- Document intake pipeline schema. Applied automatically by docker compose on first start.

CREATE TABLE IF NOT EXISTS documents (
    id             BIGSERIAL PRIMARY KEY,
    filename       TEXT        NOT NULL,
    source_type    TEXT        NOT NULL,              -- pdf | image | email | sheet | text
    source         TEXT        NOT NULL,              -- folder | upload | imap
    sha256         TEXT        NOT NULL UNIQUE,       -- same file twice is ingested once
    content        BYTEA       NOT NULL,              -- original, so reviewers can open it
    status         TEXT        NOT NULL DEFAULT 'pending',  -- pending | processing | done | ignored | failed
    document_kind  TEXT,
    error          TEXT,
    received_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    processed_at   TIMESTAMPTZ,
    processing_ms  INTEGER
);
CREATE INDEX IF NOT EXISTS documents_status_idx ON documents (status, received_at);

CREATE TABLE IF NOT EXISTS invoices (
    id              BIGSERIAL PRIMARY KEY,
    document_id     BIGINT      NOT NULL REFERENCES documents(id),
    -- current values (what gets exported; a reviewer may have edited them)
    vendor_name     TEXT,
    vendor_key      TEXT,
    invoice_number  TEXT,
    invoice_date    TEXT,
    due_date        TEXT,
    po_number       TEXT,
    currency        TEXT,
    subtotal        NUMERIC(14,2),
    tax             NUMERIC(14,2),
    total           NUMERIC(14,2),
    line_items      JSONB       NOT NULL DEFAULT '[]',
    -- what the model said, never edited: used to measure reviewer corrections
    extracted       JSONB       NOT NULL,
    confidence      JSONB       NOT NULL,
    notes           TEXT,
    issues          JSONB       NOT NULL DEFAULT '[]',
    status          TEXT        NOT NULL,   -- auto_approved | needs_review | approved | rejected | exported
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    reviewed_by     TEXT,
    reviewed_at     TIMESTAMPTZ,
    review_note     TEXT,
    exported_at     TIMESTAMPTZ,
    export_ref      TEXT
);
CREATE INDEX IF NOT EXISTS invoices_status_idx ON invoices (status);
CREATE INDEX IF NOT EXISTS invoices_dupe_idx ON invoices (vendor_key, invoice_number);

-- Append-only audit trail; the before/after report is computed from here.
CREATE TABLE IF NOT EXISTS events (
    id           BIGSERIAL PRIMARY KEY,
    document_id  BIGINT REFERENCES documents(id),
    invoice_id   BIGINT REFERENCES invoices(id),
    kind         TEXT        NOT NULL,
    detail       JSONB       NOT NULL DEFAULT '{}',
    at           TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Convenience view for Retool's review queue.
CREATE OR REPLACE VIEW review_queue AS
SELECT i.id, i.status, i.vendor_name, i.invoice_number, i.invoice_date, i.due_date,
       i.total, i.currency, i.issues, i.notes, i.confidence,
       d.filename, d.source_type, d.id AS document_id, i.created_at
FROM invoices i JOIN documents d ON d.id = i.document_id
WHERE i.status = 'needs_review'
ORDER BY i.created_at;
