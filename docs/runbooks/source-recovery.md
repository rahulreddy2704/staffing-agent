# Runbook: recover a failing requirement source

**When:** a source shows a failed status, its last success is old, or the bench team says
expected requirements are not arriving. **Who:** the agency's admin first; the engineer on call if
it is a platform fault. **Where:** Settings, Requirement sources (`/settings/sources`).

## How a source fails and recovers

- Each run is recorded with its status and error. The source keeps `last_status`, `last_error`,
  `last_success_at` and `consecutive_failures`.
- A failed run waits longer before the next try: the wait doubles with each consecutive failure,
  up to a cap. A success resets the count and the wait.
- A mailbox source keeps a cursor (for example the last IMAP message read). The cursor is kept
  only while the source's settings are unchanged. Changing the mailbox, folder or keywords starts
  it from the beginning.
- Re-running a source does not duplicate postings. Postings already stored are skipped (covered by
  `tests/modules/sources/test_runs.py`).

## Steps

1. **Read the failure.** Open the source's **Runs** sheet. The last error says what failed:
   - *Authentication* (wrong password, expired API key): re-enter the credential on the source.
     Saving a new credential re-encrypts it.
   - *Connection or timeout*: wait for the next scheduled run, or press **Run now** once. If it
     keeps failing, check the provider's status page before changing anything.
   - *Nothing new*: not a fault. Check the search keywords and the vendor inbox folder.
   - *Decrypt error*: the encryption key changed. Re-enter the credential (see
     [key rotation](key-rotation.md)).
2. **Press Test connection.** It checks the connection without storing postings. It must pass
   before you press **Run now**; the screen does not enforce this, so it is a rule for you.
3. **Press Run now once.** Then check the run shows success and the new postings appear under
   Requirements.
4. **Catch up on what was missed.** If the source was down for days, one run after the fix pulls
   what is still available from the provider. Anything the provider has already dropped can't be
   recovered from here. Tell the bench lead which period is missing.
5. **If the source must stay off**, disable it (the enabled switch) and say so on the source. A
   disabled source is not run, and the bench team must not assume its roles are being watched.

## Verify

- The source's last status is success and `consecutive_failures` is 0.
- The next scheduled run is set (`next_run_at`), and the run list shows it.
- Requirements from the period you caught up on are visible on the Requirements page.

## Escalate to the engineer on call when

- Several sources fail at once with the same error (likely a platform or provider outage).
- A run fails with an error from inside StaffPilot rather than from the provider.
- A source keeps returning duplicates or postings for the wrong agency. Disable it at once; this
  is a tenant-isolation question.
