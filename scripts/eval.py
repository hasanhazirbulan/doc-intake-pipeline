"""Score the extractor and the review routing against the answer key.

    python scripts/make_samples.py
    python scripts/eval.py                # calls the Claude API once per sample file

Reports field accuracy, whether each planted problem was caught, and the number that
matters most for a client: invoices that were auto-approved with a wrong field.
No database needed.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.extract import ClaudeExtractor, ExtractionFailed  # noqa: E402
from app.models import Status  # noqa: E402
from app.pipeline import extract_and_route  # noqa: E402
from app.validate import normalize_vendor  # noqa: E402

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
FIELDS = ("vendor_name", "invoice_number", "invoice_date", "total")


def field_ok(name: str, want, got) -> bool:
    if name == "vendor_name":
        return normalize_vendor(want) == normalize_vendor(got)
    if name == "total":
        return got is not None and abs(float(want) - float(got)) < 0.01
    return (want or "").strip().upper() == (got or "").strip().upper()


def main() -> None:
    key = json.loads((SAMPLES / "answer_key.json").read_text())
    vendors = {normalize_vendor(line) for line in (SAMPLES / "known_vendors.txt")
               .read_text().splitlines() if line.strip() and not line.startswith("#")}
    extractor = ClaudeExtractor()
    seen: set[tuple[str, str]] = set()  # stands in for the database's duplicate check

    totals = {"fields": 0, "fields_ok": 0, "invoices": 0, "found": 0,
              "auto": 0, "auto_wrong": 0, "planted": 0, "planted_caught": 0}
    rows = []
    for case in key:
        path = SAMPLES / "inbox" / case["file"]
        started = time.monotonic()
        try:
            extraction, routed = extract_and_route(
                path.name, path.read_bytes(), extractor, vendors=vendors,
                is_duplicate=lambda v, n: (v, n) in seen)
        except ExtractionFailed as e:
            rows.append({"file": case["file"], "error": str(e)})
            continue
        secs = time.monotonic() - started
        for r in routed:
            if r.invoice.invoice_number:
                seen.add((normalize_vendor(r.invoice.vendor_name), r.invoice.invoice_number))

        got_by_number = {(r.invoice.invoice_number or "").upper(): r for r in routed}
        codes = {i.code for r in routed for i in r.issues}
        wrong_fields = []
        for want in case["invoices"]:
            totals["invoices"] += 1
            r = got_by_number.get(want["invoice_number"].upper())
            if r is None:
                wrong_fields.append(f"{want['invoice_number']}: not found")
                totals["fields"] += len(FIELDS)
                continue
            totals["found"] += 1
            bad = [f for f in FIELDS if not field_ok(f, want[f], getattr(r.invoice, f))]
            totals["fields"] += len(FIELDS)
            totals["fields_ok"] += len(FIELDS) - len(bad)
            if r.status is Status.AUTO_APPROVED:
                totals["auto"] += 1
                if bad:
                    totals["auto_wrong"] += 1
            wrong_fields += [f"{want['invoice_number']}.{f}: want {want[f]!r}, "
                             f"got {getattr(r.invoice, f)!r}" for f in bad]

        for code in case["expect_issues"]:
            totals["planted"] += 1
            totals["planted_caught"] += code in codes

        rows.append({
            "file": case["file"], "note": case["note"], "seconds": round(secs, 1),
            "kind": extraction.document_kind,
            "expected_invoices": len(case["invoices"]), "extracted_invoices": len(routed),
            "routing": [r.status.value for r in routed],
            "issues": sorted(codes), "expected_issues": case["expect_issues"],
            "wrong": wrong_fields,
        })
        print(f"{case['file']:<34} {secs:5.1f}s  {', '.join(r.status.value for r in routed) or '-':<30}"
              f" {'; '.join(wrong_fields) or 'all fields correct'}")

    pct = lambda a, b: f"{100 * a / b:.0f}%" if b else "n/a"  # noqa: E731
    summary = {
        "field_accuracy": pct(totals["fields_ok"], totals["fields"]),
        "invoices_found": f"{totals['found']}/{totals['invoices']}",
        "auto_approved": f"{totals['auto']}/{totals['found']}",
        "auto_approved_with_a_wrong_field": totals["auto_wrong"],
        "planted_problems_caught": f"{totals['planted_caught']}/{totals['planted']}",
    }
    print("\n" + json.dumps(summary, indent=2))
    out = SAMPLES.parent / "eval_results.json"
    out.write_text(json.dumps({"summary": summary, "cases": rows}, indent=2))
    print(f"details: {out}")


if __name__ == "__main__":
    main()
