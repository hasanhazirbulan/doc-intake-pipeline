"""Ingest -> extract -> validate -> route -> export."""

from __future__ import annotations

import hashlib
import logging
import time
from collections.abc import Callable
from functools import lru_cache

from app import db
from app.config import settings
from app.connectors import CONNECTORS
from app.extract import ExtractionFailed, Extractor
from app.ingest.loaders import UnsupportedFile, load, source_type
from app.models import Extraction, Routed
from app.validate import check, normalize_vendor, route

log = logging.getLogger("pipeline")


@lru_cache(maxsize=1)
def known_vendors() -> frozenset[str]:
    path = settings.known_vendors_file
    if not path.exists():
        return frozenset()
    return frozenset(
        normalize_vendor(line) for line in path.read_text().splitlines()
        if line.strip() and not line.startswith("#")
    )


def extract_and_route(
    filename: str,
    content: bytes,
    extractor: Extractor,
    *,
    vendors: set[str] | frozenset[str],
    is_duplicate: Callable[[str, str], bool],
) -> tuple[Extraction, list[Routed]]:
    """The core of the pipeline, with no database: easy to test and to evaluate."""
    extraction = extractor(load(filename, content))
    seen_here: set[tuple[str, str]] = set()

    def dup(vendor_key: str, number: str) -> bool:
        return (vendor_key, number) in seen_here or is_duplicate(vendor_key, number)

    routed = []
    for inv in extraction.invoices:
        issues = check(
            inv,
            confidence_threshold=settings.confidence_threshold,
            review_amount_over=settings.review_amount_over,
            known_vendors=set(vendors),
            is_duplicate=dup,
        )
        routed.append(route(inv, issues))
        if inv.invoice_number:
            seen_here.add((normalize_vendor(inv.vendor_name), inv.invoice_number))
    return extraction, routed


def ingest(filename: str, content: bytes, source: str) -> int | None:
    """Store a file for processing. Returns the document id, or None if it's a repeat."""
    kind = source_type(filename)  # raises UnsupportedFile early, before storing
    with db.connect() as conn:
        return db.insert_document(
            conn, filename=filename, source_type=kind, source=source,
            sha256=hashlib.sha256(content).hexdigest(), content=content,
        )


def process_next(extractor: Extractor) -> bool:
    """Process one pending document. Returns False when the queue is empty."""
    with db.connect() as conn:
        doc = db.claim_next_document(conn)
        conn.commit()
        if doc is None:
            return False

        started = time.monotonic()
        try:
            extraction, routed = extract_and_route(
                doc["filename"], bytes(doc["content"]), extractor,
                vendors=known_vendors(),
                is_duplicate=lambda v, n: db.is_duplicate(conn, v, n),
            )
        except (ExtractionFailed, UnsupportedFile) as e:
            log.warning("document %s failed: %s", doc["id"], e)
            db.finish_document(conn, doc["id"], status="failed", error=str(e),
                               ms=int((time.monotonic() - started) * 1000))
            db.log_event(conn, "failed", document_id=doc["id"], error=str(e))
            return True

        for r in routed:
            db.insert_invoice(conn, doc["id"], r, normalize_vendor(r.invoice.vendor_name))
        status = "done" if routed else "ignored"
        db.finish_document(conn, doc["id"], status=status, kind=extraction.document_kind,
                           ms=int((time.monotonic() - started) * 1000))
        log.info("document %s (%s): %d invoice(s), %d need review", doc["id"],
                 doc["filename"], len(routed),
                 sum(r.status.value == "needs_review" for r in routed))
        return True


def export_ready() -> int:
    """Send approved invoices through every configured connector."""
    with db.connect() as conn:
        rows = db.ready_to_export(conn)
        if not rows:
            return 0
        refs: dict[int, list[str]] = {r["id"]: [] for r in rows}
        for name in settings.connectors:
            for inv_id, ref in CONNECTORS[name](rows).items():
                refs[inv_id].append(ref)
        exported = 0
        for inv_id, got in refs.items():
            if len(got) == len(settings.connectors):
                db.mark_exported(conn, inv_id, ";".join(got))
                exported += 1
        return exported


def scan_inbox() -> int:
    """Pick up files dropped into the inbox folder, then move them to inbox/processed."""
    inbox = settings.inbox_dir
    done_dir = inbox / "processed"
    done_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    for path in sorted(p for p in inbox.iterdir() if p.is_file() and not p.name.startswith(".")):
        try:
            if ingest(path.name, path.read_bytes(), "folder") is not None:
                count += 1
        except UnsupportedFile:
            log.info("skipping %s: unsupported type", path.name)
        path.rename(done_dir / path.name)
    return count
