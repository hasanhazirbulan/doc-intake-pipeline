"""A stand-in for Claude that replays the demo answer key. No API key, no cost.

Set EXTRACTOR=stub to click through the review queue and exports on the demo inbox.
It only knows the files written by scripts/make_samples.py; anything else comes back
as "not an invoice". Everything after extraction (checks, routing, review, export)
is the real pipeline.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.ingest.loaders import Part
from app.models import Extraction, FieldConfidence, Invoice

ANSWER_KEY = Path(__file__).resolve().parent.parent / "samples" / "answer_key.json"
SURE = FieldConfidence(vendor_name=0.97, invoice_number=0.97, invoice_date=0.95,
                       due_date=0.9, total=0.96)


class StubExtractor:
    def __init__(self, answer_key: Path = ANSWER_KEY):
        self.cases = {c["file"]: c for c in json.loads(answer_key.read_text())}

    def __call__(self, parts: list[Part]) -> Extraction:
        filename = parts[0].label.split(" (")[0] if parts else ""
        case = self.cases.get(filename)
        if case is None or not case["invoices"]:
            return Extraction(document_kind="not_an_invoice", invoices=[])
        invoices = [
            Invoice(currency="USD", confidence=SURE,
                    **{"subtotal": i["total"], "tax": 0.0, **i})
            for i in case["invoices"]
        ]
        kind = "statement" if len(invoices) > 1 else (
            "credit_note" if invoices[0].total and invoices[0].total < 0 else "invoice")
        return Extraction(document_kind=kind, invoices=invoices)
