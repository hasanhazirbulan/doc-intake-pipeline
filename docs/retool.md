# Review queue in Retool

The pipeline's API already does the work; Retool is just the screen the client's
office manager uses to clear the review queue. Build time is about 30 minutes.

> No Retool yet? `http://localhost:8000/review` is a bare-bones built-in review page
> that does the same job for demos.

## 1. Make the API reachable

Retool Cloud has to reach your API over the internet. Pick one:

- **Demo:** run a tunnel (`cloudflared tunnel --url http://localhost:8000` or `ngrok http 8000`)
  and use the URL it prints.
- **Real client:** deploy the compose stack behind HTTPS with auth in front (e.g. an
  API gateway or Cloudflare Access), or run [self-hosted Retool](https://docs.retool.com/self-hosted)
  next to it on the same private network.

Don't expose Postgres to the internet; the compose file binds it to localhost on purpose.

## 2. Resources

Create a **REST API** resource named `intake_api` with the base URL from step 1.

(Optional, for reporting) a **PostgreSQL** resource pointing at the database,
using a read-only user:

```sql
CREATE ROLE retool_ro LOGIN PASSWORD '...';
GRANT SELECT ON ALL TABLES IN SCHEMA public TO retool_ro;
```

## 3. Queries

| Name | Resource | Request |
|---|---|---|
| `getQueue` | intake_api | `GET /invoices?status=needs_review`, run on page load |
| `submitReview` | intake_api | `POST /invoices/{{ queueTable.selectedRow.id }}/review`, JSON body below |
| `runExport` | intake_api | `POST /export` |
| `getMetrics` | intake_api | `GET /metrics` |

`submitReview` body:

```json
{
  "approve": {{ approveToggle.value }},
  "reviewer": {{ current_user.fullName }},
  "corrections": {{ _.pickBy(invoiceForm.data, (v, k) => String(v ?? '') !== String(queueTable.selectedRow[k] ?? '')) }},
  "note": {{ noteInput.value }}
}
```

On success: trigger `getQueue`, clear the form.

## 4. Components

- **Table** `queueTable` ← `{{ getQueue.data }}`. Columns: vendor_name, invoice_number,
  invoice_date, total, and an `issues` column mapped with
  `{{ item.map(i => i.message).join(' · ') }}`.
- **PDF / IFrame** ← `{{ intake_api.baseURL }}/documents/{{ queueTable.selectedRow.document_id }}/file`
  so the reviewer sees the original next to the fields.
- **Form** `invoiceForm` with text inputs for vendor_name, invoice_number,
  invoice_date, due_date, po_number, currency, subtotal, tax, total; default values
  from `queueTable.selectedRow`. Highlight inputs whose name appears in
  `queueTable.selectedRow.issues.map(i => i.field)`.
- **Approve** / **Reject** buttons that set `approveToggle` and run `submitReview`.
- **Stat** tiles from `getMetrics.data`: auto-approved rate, in review, issues caught.

## 5. Hand-off checklist

- [ ] Client's reviewer can log in and clear one real invoice end to end
- [ ] Reviewer name comes from `current_user`, so the audit trail is accurate
- [ ] Bookkeeper has imported one exported CSV into the accounting system
