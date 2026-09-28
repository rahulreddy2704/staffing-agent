# clients module

The companies an agency places candidates with. Job orders link to a client (C2), and submittal
emails go to its contacts (C6).

## Endpoints (under `/api/v1`, signed in)

| Method | Path | What |
|---|---|---|
| GET | `/clients` | All clients by name; `q` filters by name |
| POST | `/clients` | `{name, website?, contacts?, notes?}`. Returns 409 if a client with the same normalized name exists |
| GET | `/clients/{id}` | One client |
| PATCH | `/clients/{id}` | Edit (only the fields sent). Renaming to an existing client's name returns 409 |

- **Contacts:** a list of `{name, email?, phone?, title?}`. Emails are lowercased, and phones are normalized to E.164.
- **Name matching:** `name_key` ignores case, punctuation and legal suffixes, so "Contoso Health, Inc.", "CONTOSO HEALTH" and "Contoso Health LLC" are one client. It's unique per agency.
- **From a job parse:** when a job order names a company that isn't a client yet, the job offers it as `suggested_client_name` instead of creating it.
- **Activities:** `client.created`, `client.updated` (`fields`).

There's no delete (jobs point at clients) and no clients page yet. Clients are picked, or added inline, in the job forms.
