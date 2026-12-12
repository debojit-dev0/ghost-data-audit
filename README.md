# ghost-data-audit

An audit agent that checks whether a person's data was *really* deleted, not just marked deleted.

A deletion workflow can say "Complete" while copies of the person are still sitting in replicas, search
indexes, support attachments, exports, analytics profiles and backups, and while a sync job quietly
recreates what was removed. `ghost-data-audit` takes a deletion request, rebuilds what existed at the audit
time from the evidence, applies the retention and deletion rules, and writes out the findings, the ordered
fix and the checks that prove the fix worked.

It was built for the HackerRank Orchestrate challenge *Ghost Data Still Exists* (October 2026), a fictional
retailer, Northstar Shop, that lost $2.4M to one customer who came back as a ghost. The challenge data is
not part of this repository.

## What it does

For every request it answers four questions:

1. **Was deletion actually requested?** Requests arrive in English, Spanish, Portuguese, French, Japanese and
   Korean. Access, correction, marketing opt-out and "please keep my account" messages are `NOT_APPLICABLE`.
2. **Who is the person?** Current and historical emails, phones and email hashes are resolved from the identity
   snapshot and its audit log, so an address changed years ago still finds the right user.
3. **What still exists at `audit_at`?** SQL snapshots, replicas, JSON bundles, service logs, a handover note,
   screenshots and PDFs are turned into facts. The newest observation captured at or before the audit time
   wins. Workflow statuses and activity results are treated as claims, never as proof.
4. **What has to happen?** Each record is checked against the deletion rules (delete, redact, anonymize,
   retain, preserve a tombstone, disable the sync, block the restore) and turned into ordered steps:
   findings, remediation, verification.

Output is `output.csv` with `case_id,deletion_status,steps_json`, where status is `COMPLETE`, `INCOMPLETE`
or `NOT_APPLICABLE`.

## How it is built

```
request -> intent -> subject (identity) -> records of the subject -> state at audit_at -> policy -> steps
```

| Piece | File |
| --- | --- |
| Deletion / not-deletion rules, six languages | `code/ghostaudit/intent.py` |
| Current and historical identifiers | `code/ghostaudit/identity.py` |
| Evidence readers: SQL, JSON, logs, text, OCR | `code/ghostaudit/readers/` |
| Record -> fact (identifiers, state) | `code/ghostaudit/factory.py` |
| Rule table and step vocabulary | `code/ghostaudit/policy.py` |
| Resource discovery and state at audit time | `code/ghostaudit/auditor.py` |
| Findings, remediation, verification | `code/ghostaudit/steps.py` |

The decisions are deterministic code. An optional model fallback (`--use-llm`) exists for request texts the
rules cannot place; it is off by default and never fires on the challenge data. The long write-up, including
what in the data forced the odd-looking rules, is in [`code/docs/ARCHITECTURE.md`](code/docs/ARCHITECTURE.md).

Some of the rules worth knowing about:

- A file only counts if it was captured at or before the audit time; later evidence is never cited.
- Evidence older than the request, or first seen long after the audit, is not attributed to the request.
- Anonymized profiles and deleted accounts have no identifier by design, so they are recovered from the
  deletion worker's activity around the report time, and only when the match is forced.
- Ambiguous matches are left out. A wrong id is both a missing and an extra step.

## Run it

Python 3.11, standard library only.

1. Put the challenge's `dataset/` folder at the repository root (it is not included here).
2. Run:

```bash
python3 code/main.py                  # writes output.csv for dataset/deletion_requests.csv
python3 code/main.py --samples        # run the public samples
python3 code/evaluation/main.py       # score the samples against dataset/sample_output.csv
python3 code/evaluation/main.py --custom
python3 -m unittest discover -s code/tests -v
```

Screenshots and PDFs need two small libraries for text extraction:
`pip install -r code/requirements-ocr.txt`. The text is cached in `code/cache/ocr_text.json` after the first run (the
cache is git-ignored), so later runs do not repeat the OCR. Without the libraries the agent still runs and
skips those files with a warning.

## Results

On the 32 public samples, which were also used while building the rules, so this is an in-sample figure:

| Measure | Result |
| --- | --- |
| Status accuracy | 32 / 32 (100 %) |
| Rows identical to the reference | 29 / 32 (90.6 %) |
| Step accuracy | 190 / 193 (98.4 %) |
| Field accuracy | 96.7 % |

The three differing samples contain ids that appear in no participant file, or a choice between equally
plausible accounts. Six extra evaluation cases (upper-case emails, an intermediate old email, a Korean
request, a look-alike customer, an access request that mentions "delete", evidence captured after the audit
time) all pass. Details and known gaps are in
[`code/evaluation/evaluation_report.md`](code/evaluation/evaluation_report.md).

## Repository layout

```
code/
  main.py              entry point
  ghostaudit/          the audit engine
  evaluation/          scorer, extra cases, reports
  tests/               format and rule checks
  prompts/             prompt for the optional model fallback
  docs/                architecture notes
```

## License

MIT
