# Hyperswitch sandbox payment checks

Hyperswitch is an optional, standalone payment test target. StaffPilot continues using
Stripe for subscriptions, seat changes, hosted checkout, the customer portal and webhooks.
This script does not connect Hyperswitch to the StaffPilot billing page or mark agencies
as subscribed. Existing fake-provider unit tests remain in place.

## Setup

1. Sign in to the [Hyperswitch Control Center](https://app.hyperswitch.io) and select its
   **sandbox** environment. Create a dedicated test business profile.
2. Enable the **FauxPay** dummy connector for that profile with card payments enabled.
   Use this profile only for dummy testing; do not add real processor credentials.
3. Obtain the sandbox merchant's secret API key and the profile ID. The script uses the
   v1 API at `https://sandbox.hyperswitch.io`; a publishable SDK key cannot authenticate it.
4. Set these environment variables locally through your terminal or secret manager:
   `HYPERSWITCH_SANDBOX_API_KEY` and `HYPERSWITCH_SANDBOX_PROFILE_ID`.
   These are script inputs, not StaffPilot application settings. Do not paste keys into
   chat, source control, browser JavaScript or production configuration. The script reads
   process environment variables only; it does not load `.env` files.

From the repository root in PowerShell:

```powershell
& apps/api/.venv/Scripts/python.exe scripts/hyperswitch_smoke.py
```

No SDK or additional dependency is needed: the existing API environment includes httpx.
Self-hosting Hyperswitch and running Docker are unnecessary for this hosted check.

## What runs

The script fixes the destination to the HTTPS sandbox, disables redirects, explicitly
selects `fauxpay`, and uses only synthetic cards. It creates a USD 1.00 successful payment
with `4242424242424242`, a declined payment with `4000000000000002`, and a full refund
against the successful payment. Expiry is generated in the future. Each request has a
20-second timeout; no retries run automatically. Every run creates new sandbox records.

It checks IDs, connector, amount, currency and final statuses. An HTTP 400 during the
decline case triggers retrieval of that run's payment to verify an actual card decline;
authentication and configuration errors do not count as successful decline checks.
Pending states fail rather than count as completed. Inspect the sandbox dashboard after
a failure; earlier successful test records can remain, including an unrefunded dummy
payment if the script stops before the refund. Dummy payments expire after two days.

Expected successful output:

```text
PASS: payment
PASS: decline
PASS: full refund
```

Exit codes: `0` all checks passed; `1` request/outcome failure; `2` missing credentials.
Output excludes API keys, card details, client secrets and raw responses.

## Offline verification

```powershell
& apps/api/.venv/Scripts/python.exe -m pytest -q scripts/tests/test_hyperswitch_smoke.py
& apps/api/.venv/Scripts/python.exe -m ruff check --config apps/api/pyproject.toml scripts/hyperswitch_smoke.py scripts/tests
& apps/api/.venv/Scripts/python.exe -m ruff format --check --config apps/api/pyproject.toml scripts/hyperswitch_smoke.py scripts/tests
```

These tests use httpx MockTransport and make no network calls or database writes. They
check payment/refund requests, genuine-decline handling, mismatched/pending outcomes,
HTTP/transport errors, malformed responses, missing credentials and safe error output.
Offline success is not live Hyperswitch evidence and does not validate Stripe billing.
Note: the offline tests are unit tests and are kept per CLAUDE.md rule 9.

Decision needed: `scripts/hyperswitch_smoke.py` calls a vendor API directly; CLAUDE.md rule 4
restricts vendor calls to `integrations/` or `ai/`. Default: keep it as a standalone opt-in
script outside the app; owner to confirm.

## Verification recorded 2026-10-27

- Offline suite: **29 passed** in 0.30 seconds.
- Ruff with the existing API configuration: lint passed; both files already formatted.
- Missing-credential execution: stopped before network access, as intended.
- Live Hyperswitch transactions: **not run**; sandbox API key and profile ID unavailable.
- Application/browser/extension suites: not rerun for this isolated script addition;
  existing release gates and Stripe verification requirements remain unchanged.
- Independent code and scope review found no critical/high issue. Adversarial review
  identified malformed decline-message coercion; explicit string validation and two
  regression cases now reject it.
- Ruflo routing was attempted as required by AGENTS.md, but its policy ledger reported
  `policy-ledger-anchor-missing`. The ledger was not changed; native advisors reviewed
  the plan, code and verification instead.

## Sources

- [Official repository and hosted sandbox overview](https://github.com/juspay/hyperswitch)
- [Dummy connector cards and restrictions](https://docs.hyperswitch.io/other-features/connectors/activate-connector-on-hyperswitch/test-a-payment-with-connector)
- [v1 payment creation, manual connector selection and authentication](https://api-reference.hyperswitch.io/v1/payments/payments--create)
- [v1 refund creation](https://api-reference.hyperswitch.io/v1/refunds/refunds--create)
