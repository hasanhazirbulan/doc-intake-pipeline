"""Print the measured half of the before/after write-up as Markdown.

    python scripts/report.py > docs/results.md

Paste the output into CASE_STUDY.md. Hours saved is an estimate built on the
per-invoice minutes you timed with the client; everything else is measured.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.metrics import summary  # noqa: E402


def main() -> None:
    m = summary()
    d, i, t = m["documents"], m["invoices"], m["time"]
    rate = f"{100 * i['auto_approved_rate']:.0f}%" if i["auto_approved_rate"] is not None else "n/a"
    print("## Results (measured from the pipeline database)\n")
    print("| | |\n|---|---|")
    print(f"| Documents received | {d['received']} ({', '.join(f'{k}: {v}' for k, v in d['by_type'].items())}) |")
    print(f"| Invoices extracted | {i['extracted']} |")
    print(f"| Auto-approved (no human touch) | {i['auto_approved']} ({rate}) |")
    print(f"| Sent to review | {i['sent_to_review']} |")
    print(f"| Reviewed invoices a person corrected | {i['invoices_with_corrections']} of {i['reviewed']} |")
    print(f"| Rejected in review | {i['rejected_in_review']} |")
    print(f"| Non-invoices filtered out | {d['not_invoices']} |")
    print(f"| Failed documents | {d['failed']} |")
    print(f"| Median processing time per document | {d['median_processing_seconds']} s |")
    print(f"| Median wait in review queue | {i['median_hours_in_review_queue']} h |")
    print("\n### Problems caught before they reached the books\n")
    print("| Check | Count |\n|---|---|")
    for code, n in m["issues_caught"].items():
        print(f"| `{code}` | {n} |")
    if i["corrected_fields"]:
        print("\n### Fields reviewers had to fix\n")
        print("| Field | Times corrected |\n|---|---|")
        for f, n in sorted(i["corrected_fields"].items(), key=lambda kv: -kv[1]):
            print(f"| {f} | {n} |")
    print("\n### Time (estimate)\n")
    print(f"Manual entry at {t['assumed_manual_minutes_per_invoice']} min/invoice: "
          f"**{t['manual_hours_for_this_volume']} h**. With the pipeline, only reviewed "
          f"invoices take time, at {t['assumed_review_minutes_per_invoice']} min each: "
          f"**{t['hours_with_pipeline']} h**. Estimated saving: "
          f"**{t['estimated_hours_saved']} h** for this volume.")


if __name__ == "__main__":
    main()
