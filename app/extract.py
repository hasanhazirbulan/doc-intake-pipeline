"""Extract invoice fields from a document with Claude.

Uses structured outputs (`output_config.format`) so the reply is always valid JSON in
the shape below, then validates it again with Pydantic before anything downstream
trusts it.
"""

from __future__ import annotations

import base64
import json
from typing import Protocol

import anthropic

from app.config import settings
from app.ingest.loaders import Part
from app.models import Extraction

SYSTEM_PROMPT = """\
You read supplier documents for a small business's accounts-payable desk and pull out
the fields their bookkeeper types into the accounting system.

The documents are messy: scanned PDFs, forwarded emails with the invoice in the body or
in an attachment, and supplier spreadsheets that list several invoices. Treat each
distinct invoice (or credit note) as its own entry in `invoices`. A remittance, quote,
marketing email or order confirmation is `not_an_invoice` with an empty list.

Rules:
- Copy values as printed. Never compute or guess a value that isn't on the page: leave
  it null instead. (Downstream code checks the arithmetic.)
- Dates as yyyy-mm-dd. If a date is ambiguous (03/04/2026 with no locale cue), pick the
  most likely reading, lower that field's confidence, and say why in `notes`.
- Amounts as plain numbers in the invoice currency; credit notes as negative totals.
- `confidence` is your honest probability (0-1) that each field is exactly right.
  Use values under 0.8 when the text is blurry, cut off, handwritten, or inferred.
- Put anything a reviewer should know in `notes` (e.g. "total handwritten over a
  crossed-out figure", "two different invoice numbers on the page").
"""


def _nullable(t: str) -> dict:
    return {"anyOf": [{"type": t}, {"type": "null"}]}


_CONF = {"type": "number"}

INVOICE_SCHEMA = {
    "type": "object",
    "properties": {
        "vendor_name": _nullable("string"),
        "invoice_number": _nullable("string"),
        "invoice_date": _nullable("string"),
        "due_date": _nullable("string"),
        "po_number": _nullable("string"),
        "currency": _nullable("string"),
        "subtotal": _nullable("number"),
        "tax": _nullable("number"),
        "total": _nullable("number"),
        "line_items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "description": {"type": "string"},
                    "quantity": _nullable("number"),
                    "unit_price": _nullable("number"),
                    "amount": _nullable("number"),
                },
                "required": ["description", "quantity", "unit_price", "amount"],
                "additionalProperties": False,
            },
        },
        "confidence": {
            "type": "object",
            "properties": {
                k: _CONF
                for k in ("vendor_name", "invoice_number", "invoice_date", "due_date", "total")
            },
            "required": ["vendor_name", "invoice_number", "invoice_date", "due_date", "total"],
            "additionalProperties": False,
        },
        "notes": _nullable("string"),
    },
    "required": [
        "vendor_name", "invoice_number", "invoice_date", "due_date", "po_number",
        "currency", "subtotal", "tax", "total", "line_items", "confidence", "notes",
    ],
    "additionalProperties": False,
}

EXTRACTION_SCHEMA = {
    "type": "object",
    "properties": {
        "document_kind": {
            "type": "string",
            "enum": ["invoice", "statement", "credit_note", "not_an_invoice"],
        },
        "invoices": {"type": "array", "items": INVOICE_SCHEMA},
    },
    "required": ["document_kind", "invoices"],
    "additionalProperties": False,
}


class ExtractionFailed(RuntimeError):
    pass


class Extractor(Protocol):
    def __call__(self, parts: list[Part]) -> Extraction: ...


def _content_blocks(parts: list[Part]) -> list[dict]:
    blocks: list[dict] = []
    for p in parts:
        blocks.append({"type": "text", "text": f"--- {p.label} ---"})
        if p.kind == "pdf":
            blocks.append({
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": "application/pdf",
                    "data": base64.standard_b64encode(p.data).decode(),
                },
            })
        elif p.kind == "image":
            blocks.append({
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": p.media_type,
                    "data": base64.standard_b64encode(p.data).decode(),
                },
            })
        else:
            blocks.append({"type": "text", "text": p.text})
    blocks.append({"type": "text", "text": "Extract every invoice in the material above."})
    return blocks


class ClaudeExtractor:
    def __init__(self, client: anthropic.Anthropic | None = None):
        self.client = client or anthropic.Anthropic()

    def __call__(self, parts: list[Part]) -> Extraction:
        response = self.client.beta.messages.create(
            model=settings.claude_model,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": _content_blocks(parts)}],
            output_config={
                "effort": settings.claude_effort,
                "format": {"type": "json_schema", "schema": EXTRACTION_SCHEMA},
            },
            # If a safety classifier declines (rare on invoices), let the API retry on
            # its recommended fallback model instead of failing the document.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )

        if response.stop_reason == "refusal":
            raise ExtractionFailed(f"Model declined: {response.stop_details}")
        if response.stop_reason == "max_tokens":
            raise ExtractionFailed("Output hit max_tokens; document may be too long")

        text = next((b.text for b in response.content if b.type == "text"), None)
        if text is None:
            raise ExtractionFailed("No text block in response")
        try:
            return Extraction.model_validate(json.loads(text))
        except (json.JSONDecodeError, ValueError) as e:
            raise ExtractionFailed(f"Bad extraction payload: {e}") from e
