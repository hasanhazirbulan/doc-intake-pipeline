"""Data shapes shared across the pipeline."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class LineItem(BaseModel):
    description: str
    quantity: float | None = None
    unit_price: float | None = None
    amount: float | None = None


class FieldConfidence(BaseModel):
    vendor_name: float = Field(ge=0, le=1)
    invoice_number: float = Field(ge=0, le=1)
    invoice_date: float = Field(ge=0, le=1)
    due_date: float = Field(ge=0, le=1)
    total: float = Field(ge=0, le=1)


class Invoice(BaseModel):
    """One invoice as extracted from a document. Dates are ISO yyyy-mm-dd strings."""

    vendor_name: str | None = None
    invoice_number: str | None = None
    invoice_date: str | None = None
    due_date: str | None = None
    po_number: str | None = None
    currency: str | None = None
    subtotal: float | None = None
    tax: float | None = None
    total: float | None = None
    line_items: list[LineItem] = Field(default_factory=list)
    confidence: FieldConfidence
    notes: str | None = None  # anything the model thinks a human should know


class Extraction(BaseModel):
    """Everything found in one document. A supplier statement can hold several invoices."""

    document_kind: str  # invoice | statement | credit_note | not_an_invoice
    invoices: list[Invoice] = Field(default_factory=list)


class Status(str, Enum):
    AUTO_APPROVED = "auto_approved"
    NEEDS_REVIEW = "needs_review"
    APPROVED = "approved"  # approved by a person after review
    REJECTED = "rejected"
    EXPORTED = "exported"


class Issue(BaseModel):
    code: str  # machine-readable, e.g. "total_mismatch"
    field: str | None = None
    message: str


class Routed(BaseModel):
    invoice: Invoice
    issues: list[Issue]
    status: Status
