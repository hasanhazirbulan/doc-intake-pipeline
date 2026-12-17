"""Background worker: pull new documents in, process them, push approved ones out.

    python -m app.worker          # loop forever
    python -m app.worker --once   # drain the queue once and exit
"""

from __future__ import annotations

import argparse
import logging
import os
import time

from app import db, pipeline
from app.extract import ClaudeExtractor
from app.ingest import imap

log = logging.getLogger("worker")


def tick(extractor) -> None:
    pipeline.scan_inbox()
    for name, raw in imap.fetch_unread():
        pipeline.ingest(name, raw, "imap")
    while pipeline.process_next(extractor):
        pass
    exported = pipeline.export_ready()
    if exported:
        log.info("exported %d invoice(s)", exported)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=int, default=30, help="seconds between polls")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")

    db.init_schema()
    if os.environ.get("EXTRACTOR") == "stub":
        from app.stub import StubExtractor

        log.warning("EXTRACTOR=stub: replaying the demo answer key, not calling Claude")
        extractor = StubExtractor()
    else:
        extractor = ClaudeExtractor()
    while True:
        try:
            tick(extractor)
        except Exception:
            # Keep the worker alive through a bad mailbox poll or a database blip.
            if args.once:
                raise
            log.exception("tick failed; retrying next interval")
        if args.once:
            return
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
