# branding module

Agency logo, brand name, accent colour and resume template. Used for branded exports.

## Endpoints (under `/api/v1`, admin only)

| Method | Path | What |
|---|---|---|
| GET | `/agency/branding` | Current branding dict (`logo_key`, `brand_name`, `accent_color`, `resume_template`) |
| PATCH | `/agency/branding` | `{brand_name?, accent_color?, resume_template?}`. `accent_color` is `#rrggbb`; `resume_template` is `classic` or `compact` |
| POST | `/agency/branding/logo` | Multipart upload, field `file`. Stores the logo and sets `logo_key` |

`main.py` caps the logo route's request body at 6 MB (`MAX_LOGO_REQUEST_BYTES`, from `router.py`).

## Tables

None. Branding is stored in `agencies.settings["branding"]` (JSON on the `agencies` row).

## Storage

- Logo bytes go through `integrations/file_storage.get_file_storage()` (`STORAGE_BACKEND` `local` or `s3`).
- Key format: `branding/logo-{agency_id}-{8 hex chars}`. A new upload gets a new key; the old file is not deleted.
- The file is not passed to the virus scanner (`integrations/virus_scan` is used only by resumes).

## Validation

- Logo: non-empty, at most 5 MB, content type `image/png`, `image/jpeg` or `image/webp`. SVG is refused.
- Brand name at most 100 characters; colour and template patterns as above (Pydantic, in `router.py`).

## Celery and settings

No tasks. No env vars are read by this module (storage settings come from `integrations/file_storage`).

## Activities

- `branding.updated` on `agency` entity. Logged only when a value changes; metadata is the branding dict without `logo_key`.

## Open gaps (confirmed in code)

- `get_branding()` has no caller outside this module, so no export reads the branding yet.
- Logo uploads are not virus-scanned.
- Old logo files are left in storage when replaced.
