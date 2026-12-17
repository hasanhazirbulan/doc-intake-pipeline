"""HTTP API: upload documents, work the review queue, trigger exports, read metrics.

Retool (or the minimal /review page) sits on top of these endpoints.
"""

from __future__ import annotations

import mimetypes
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from app import db, metrics, pipeline
from app.ingest.loaders import UnsupportedFile

app = FastAPI(title="Document Intake Pipeline")


class Review(BaseModel):
    approve: bool
    reviewer: str = Field(min_length=1)
    corrections: dict[str, str | float | None] = Field(default_factory=dict)
    note: str | None = None


@app.get("/health")
def health():
    with db.connect() as conn:
        conn.execute("SELECT 1")
    return {"ok": True}


@app.post("/documents", status_code=201)
async def upload(file: UploadFile):
    content = await file.read()
    try:
        doc_id = pipeline.ingest(file.filename or "upload", content, "upload")
    except UnsupportedFile as e:
        raise HTTPException(415, str(e)) from e
    if doc_id is None:
        return {"duplicate": True, "message": "This exact file was already received."}
    return {"document_id": doc_id}


@app.get("/documents")
def documents(status: str | None = None):
    with db.connect() as conn:
        q = """SELECT id, filename, source_type, source, status, document_kind, error,
                      received_at, processed_at, processing_ms FROM documents"""
        if status:
            return conn.execute(q + " WHERE status = %s ORDER BY id DESC", (status,)).fetchall()
        return conn.execute(q + " ORDER BY id DESC LIMIT 200").fetchall()


@app.get("/documents/{doc_id}/file")
def document_file(doc_id: int):
    with db.connect() as conn:
        row = conn.execute("SELECT filename, content FROM documents WHERE id = %s",
                           (doc_id,)).fetchone()
    if row is None:
        raise HTTPException(404)
    media = mimetypes.guess_type(row["filename"])[0] or "application/octet-stream"
    if media.startswith("text/") or row["filename"].endswith(".eml"):
        media = "text/plain; charset=utf-8"
    return Response(bytes(row["content"]), media_type=media,
                    # Originals are untrusted: never let the browser sniff them as HTML.
                    headers={"X-Content-Type-Options": "nosniff"})


@app.get("/invoices")
def invoices(status: str | None = None):
    with db.connect() as conn:
        return db.list_invoices(conn, status)


@app.get("/invoices/{invoice_id}")
def invoice(invoice_id: int):
    with db.connect() as conn:
        row = db.get_invoice(conn, invoice_id)
    if row is None:
        raise HTTPException(404)
    return row


@app.post("/invoices/{invoice_id}/review")
def review(invoice_id: int, body: Review):
    try:
        with db.connect() as conn:
            row = db.review_invoice(conn, invoice_id, approve=body.approve,
                                    reviewer=body.reviewer, corrections=body.corrections,
                                    note=body.note)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if row is None:
        raise HTTPException(409, "Invoice not found or not waiting for review")
    return row


@app.post("/export")
def export():
    return {"exported": pipeline.export_ready()}


@app.get("/metrics")
def get_metrics():
    return metrics.summary()


@app.get("/review", response_class=HTMLResponse)
def review_page():
    return (Path(__file__).parent / "review.html").read_text()
