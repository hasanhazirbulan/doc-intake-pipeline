"""Assert the demo run's outcomes (run after `EXTRACTOR=stub python -m app.worker --once`).

Used by CI so the numbers in the README stay true. Checks routing, issue codes,
exports, the file-level dedupe and the review/correction path.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import db, metrics, pipeline  # noqa: E402

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


def main() -> None:
    key = json.loads((SAMPLES / "answer_key.json").read_text())
    with db.connect() as conn:
        rows = conn.execute(
            """SELECT d.filename, i.invoice_number, i.status, i.issues
               FROM invoices i JOIN documents d ON d.id = i.document_id"""
        ).fetchall()
    by_file: dict[str, set[str]] = {}
    for r in rows:
        by_file.setdefault(r["filename"], set()).update(i["code"] for i in r["issues"])

    for case in key:
        got = by_file.get(case["file"], set())
        want = set(case["expect_issues"])
        assert want <= got, f"{case['file']}: expected {want}, got {got}"
        if not want:
            assert not got, f"{case['file']}: unexpected issues {got}"
        print(f"ok  {case['file']:<34} {', '.join(sorted(got)) or 'clean'}")

    m = metrics.summary()
    inv = m["invoices"]
    assert m["documents"]["received"] == 12, m["documents"]
    assert m["documents"]["not_invoices"] == 1
    assert (inv["extracted"], inv["auto_approved"], inv["sent_to_review"]) == (13, 8, 5), inv
    assert inv["exported"] == 8, inv

    sample = SAMPLES / "inbox" / "01_harbor_HP-20417.pdf"
    assert pipeline.ingest(sample.name, sample.read_bytes(), "upload") is None, "dedupe failed"

    with db.connect() as conn:
        flagged = next(r for r in db.list_invoices(conn, "needs_review")
                       if r["invoice_number"] == "DRS-88213")
        db.review_invoice(conn, flagged["id"], approve=True, reviewer="ci",
                          corrections={"total": "325.41"}, note=None)
    assert pipeline.export_ready() == 1
    assert metrics.summary()["invoices"]["corrected_fields"] == {"total": 1}
    print("\nall demo outcomes verified: 12 documents, 13 invoices, 8 auto-approved, "
          "5 flagged, 1 corrected and exported")


if __name__ == "__main__":
    main()
