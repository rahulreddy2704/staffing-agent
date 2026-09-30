# StaffPilot Apply Assistant (Chrome extension, BS5)

Fills a job application form with a bench consultant the recruiter prepared in StaffPilot, and
attaches their resume. **It never submits.** The recruiter reviews the form, clicks the site's
own Submit button, then clicks **I submitted it** in the extension, which records the submission
in StaffPilot (and checks rule 18, one end client per consultant, again).

## How it works

1. In StaffPilot, the recruiter clicks **Apply** on a requirement. That prepares a "ready"
   submission: the consultant, the rate and the resume to send (BS4's approved tailored resume,
   or their own).
2. On the posting, the extension's panel shows the recruiter's prepared submissions, with the
   one for this posting first. It matches links by posting id, so a Dice job page and its apply
   wizard count as the same posting.
3. **Fill form** types only into empty fields it's sure about: name, email, phone, city and
   state, LinkedIn, current title, years of experience, rate and availability. It also answers
   sponsorship and work-authorization questions when the visa settles them. It attaches the
   resume to the resume input, never to a cover letter. It leaves everything else, including
   custom questions, for the recruiter, and says how many required ones are left.
4. The recruiter submits on the site, then clicks **I submitted it**.

Supported sites: Dice (`www.dice.com`) and Greenhouse (`boards.greenhouse.io`,
`job-boards.greenhouse.io`). LinkedIn isn't one: its terms forbid automation, so the portal just
opens the posting there.

## The no-auto-submit guarantee (rule 15)

There's no code path that could submit a form. The content script doesn't call `submit()` or
`requestSubmit()`, doesn't click elements, doesn't dispatch submit, click or key events, and
doesn't press Enter. Two kinds of test enforce this:

- `tests/no-submit.spec.ts` scans `src/` and the built extension for any of those patterns.
- `tests/extension.spec.ts` counts `submit` events on the fixture forms while the extension
  fills them and while the recruiter clicks **I submitted it**. The count must stay zero.

## Build and load

```bash
cd apps/extension
npm install
npm run build                 # dist/, for http://localhost:3000
PORTAL_ORIGINS=https://app.example.com npm run build   # a production build
```

Then in Chrome, open `chrome://extensions`, turn on Developer mode, click **Load unpacked** and
pick `apps/extension/dist/`.

`PORTAL_ORIGINS` is the only place the extension can reach. It becomes `host_permissions` and
`externally_connectable`. The extension calls the API through the portal's own origin
(`<portal>/api/v1`, which Next.js proxies), so no API address is exposed.

## Connecting

Click the toolbar button, then **Connect**. That opens the portal at
**Settings → Chrome extension**, where **Connect extension** creates a token and hands it to the
extension. The handoff is `chrome.runtime.sendMessage(extensionId, {type: "staffpilot:connect",
token, portalOrigin})`, accepted only from a configured portal origin, and only for that origin.
If the handoff isn't possible, the page shows the token once, to paste into the popup.

Tokens (`spx_…`) are stored in StaffPilot as a SHA-256 hash only. Each is valid for 90 days and
works only on `/extension/*`. They can be revoked on the same settings page. A revoked or
expired token disconnects the extension on its next request.

## Tests

```bash
npm run typecheck
npm test        # builds dist/, then Playwright builds dist-test/ and runs the suite
```

The suite loads the built extension in Chromium. Fixture pages stand in for Dice and Greenhouse:
the real URLs are routed to `tests/fixtures/`, so the real manifest's content-script matches are
exercised. A mock StaffPilot API runs on 127.0.0.1.

## What's manual

- Real Dice applications need a signed-in Dice account, and Dice changes its markup. Check the
  apply wizard by hand after loading the extension. The generic field matcher
  (`src/lib/fields.ts`) covers most label changes.
- Publishing to the Chrome Web Store (listing, privacy policy, a fixed extension id for the
  portal's origin list) is not done yet.
