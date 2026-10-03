# vendors module (BS2)

The staffing companies that post requirements. A requirement's `vendor_id` points here.

- **Found** by email domain first: a domain names one company, and free-mail domains
  (gmail.com, outlook.com, …) are never stored. Then by normalized company name
  (`normalize.company_key`: "Nimbusly Systems, Inc." = "nimbusly systems").
- **Created** on first sight by requirement intake, with the company named in the posting's
  signature (or the board's company, or the domain), and the contact who posted. Callers hold
  the per-agency requirements lock, so two postings from a new vendor can't create it twice.
- **Contacts** are the recruiters seen posting for the vendor (at most 20).
- **Tier** (1 = direct with the end client … 3 = several layers away) and **notes** are a
  recruiter's. **`response_rate`** is the share of the vendor's sent submissions it replied
  to, refreshed by BS6 on every send and status move (`submissions/stats.py`).

## Endpoints (under `/api/v1`)

| Method | Path | What |
|---|---|---|
| GET | `/vendors` | `q` (company or domain), `limit`, `offset` → `{items, total}`, most active first, each with `requirement_count` |
| GET | `/vendors/{id}` | One vendor |
| PATCH | `/vendors/{id}` | `company`, `domain`, `contacts`, `tier`, `notes`. A name or domain another vendor has gets a 409. A free-mail domain gets a 422 |

## Activities

`vendor.created` (`company`, `domain`), `vendor.updated` (`fields`).
