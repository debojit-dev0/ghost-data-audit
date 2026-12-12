# Notes for explaining the project

Short answers to the questions a reviewer is likely to ask.

**What is the architecture?** Readers turn every evidence file into `Fact` objects (record id, kind, state,
identifiers, time, source file). A registry indexes them. The auditor resolves the person, finds their
records, picks the newest allowed observation per record, and the policy table turns violations into
findings, remediation and verification steps.

**How are the three statuses decided?** `NOT_APPLICABLE` when the request text does not authorise deletion.
`INCOMPLETE` when any record of the person is present, exposed or active at `audit_at`. Otherwise `COMPLETE`.

**How do you avoid trusting the workflow?** `reported_status` and activity results are never used as state.
They are used only as hints for linking: the deletion worker's result mirrors the reported status, which
helps pair keyless accounts with requests.

**How is time handled?** A file counts only if its manifest capture time is at or before `audit_at`. Evidence
older than the request, or first seen more than ten days after the audit, is not attributed to the request.

**How are historical identifiers handled?** `user_audit_log.csv` adds every old email, phone and hash to the
subject, so a request from an address changed years ago still resolves.

**What did you do about records with no identifier?** Anonymized profiles and deleted accounts carry none by
design. They are recovered from the deletion worker's events near the report time, and only when the
match is forced; ambiguous ones are left out instead of guessed.

**Where does it fail?** Some audit-record ids exist only in the hidden answers, and some blocks of requests
share a report time with indistinguishable accounts. The evaluation report counts them.

**Why no language model?** The decisions are rule-shaped and need to be reproducible. A model is wired in only
as an optional fallback for request intent, and it was never needed on the supplied data.

**How was it evaluated?** 32 public samples (in-sample, 100% status, 90.6% exact rows), six extra cases,
and nine invariant tests on the 518-row output (format, ordering, evidence never captured after `audit_at`).
