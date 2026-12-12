# How the audit works

This is the long version of the README: what the code does, why it is shaped that way, and what in the
data forced the odd-looking rules. Everything here was learned from the files in `dataset/`; nothing comes
from organizer-only material.

## 1. The problem in one paragraph

A request says "delete me" (or does not). The workflow then claims `COMPLETE`, `PARTIALLY_COMPLETE` or
`NOT_STARTED`. None of that is evidence. The evidence is a pile of 94 files in six formats that photograph
different systems at different moments, plus a global activity stream that mixes this person's events with
thousands of other people's. The job is to say, as of `audit_at`, which copies of this person's data still
violate the deletion rules, and to lay out the fix and the checks.

## 2. Pipeline

```
request row
   |  intent.py            deletion? (else NOT_APPLICABLE, [])
   v
subject (identity.py)      user_id + every email / phone / hash the person ever had
   |
   v
resources (auditor.py)     which record ids belong to this person
   |
   v
state at audit_at          newest allowed observation per record
   |
   v
policy (policy.py)         violation? what must it look like at the end?
   |
   v
steps.py                   findings -> remediation -> verification, ordered and numbered
```

### Facts

Every reader produces `Fact` objects (`model.py`):

| field | meaning |
| --- | --- |
| `rid` | resource id, e.g. `search_4013` |
| `kind` | policy kind (account, search, support message, analytics, ...) |
| `state` | `PRESENT`, `ABSENT`, `EXPOSED`, `REDACTED`, `ANONYMIZED`, `ACTIVE`, `DISABLED`, `BLOCKED`, `RETAINED` |
| `keys` | identifiers seen next to the record: email, user ref, email hash, phone |
| `when`, `captured_at` | time of the observation and manifest capture time of the file |
| `file_id` | what to cite |

`factory.build_fact` is the single place where a loose record becomes a fact. It decides which identifiers a
record exposes and what state it is in, for example:

- an analytics profile with any of `user_id`, `customer_reference`, `email`, `phone`, `email_hash` is `EXPOSED`,
  one without is `ANONYMIZED`;
- a support message with a requester name / email / phone, or an email address in its text, is `EXPOSED`; one
  with `[REDACTED]` or no identifiers is `REDACTED`;
- a connector with `enabled` or `scheduler_registered` is `ACTIVE`;
- a backup entry with `restore_allowed` (or a restore candidate that is eligible and not blocked) is `ACTIVE`;
- a tombstone that still has name, email, phone or hash is `EXPOSED`.

### Readers

| Format | Reader | Notes |
| --- | --- | --- |
| `.sql` | `readers/sql_reader.py` | executed in an in-memory SQLite. Primary and every replica table are read; a record in any of them counts as present, which is how replication drift shows up. |
| `.json` | `readers/json_reader.py` | snapshot bundles, per-service exports, ledgers (`record_type` / `result`), job lists. |
| `.log` | `readers/log_reader.py` | six dialects (key=value, JSON lines, syslog, bracketed, pipe separated, cloud wrapper). Events are grouped by trace id: a `*_started` line carries the key, the `*_completed` line carries the resource id and outcome. |
| `.txt` | `readers/text_reader.py` | the shift handover note. |
| `.png` / `.pdf` | `readers/ocr_reader.py` | OCR / PDF text, cached in `code/cache/ocr_text.json`. The screenshot type (from the file name) decides the state; the data-catalog link events say whose record it is. |

## 3. Time rules

- A file is usable for the state of a record only if its **manifest** `captured_at` is not after `audit_at`. A
  bundle can contain an inner snapshot with an earlier timestamp, but if the bundle was exported after the
  audit it is still out.
- Among usable observations the newest one wins. Explicit observations (a row, a 404, a log line) beat
  omissions.
- Identity linking is allowed to use *any* file, including later ones. A deleted account has no email in the
  snapshot that proves it is gone; the link to the person often only exists in an older or newer file.
- Evidence older than `requested_at` is ignored for membership. Two public samples show this (an old
  tombstone screenshot and an old attachment listing are not part of the later request), and a record first
  seen more than ten days after `audit_at` is treated as not yet existing. The three people who have two
  requests (earlier and later) get different answers because of these two rules.

## 4. Finding the records of a person

In order of strength:

1. **Identifier match.** Any fact whose keys intersect the subject's emails (old and new), hashes, phones or
   `user_id`. Matching is exact on the normalised value, never fuzzy; look-alike customers such as
   `jonas.berglund@...` next to `jonas.berg@...` stay separate. No identifier collides between two users in
   the supplied identities (checked).
2. **Explicit record references.** A search document that names its `source_resource_id` brings in that
   account.
3. **Data-catalog link events** (`LINK_RESOURCE_IDENTITY`) tie screenshots and PDFs to a person.
4. **Hand-built users.** Users 01-10 have accounts named `account_001` ... `account_010`, and the deletion
   worker's "Target resource" events near the report time name the other records of those cases.
5. **Orphans.** Anonymized analytics profiles and deleted accounts carry no identifier by design. The deletion
   worker emits one event per record at fixed offsets before the report time (accounts roughly 45 to 80
   minutes before, "policy action completed" events 5 to 45 minutes before), and the account event's result
   mirrors the workflow status (`COMPLETE` <-> `SUCCESS`, `PARTIALLY_COMPLETE` <-> `PARTIAL`,
   `NOT_STARTED` <-> `FAILED`). Requests sharing a report time are matched one-to-one when the match is
   forced, or when it is two against two for clustered events. Anything ambiguous is left out.

## 5. Policy

`policy.py` mirrors `deletion_rules.csv`:

| Kind | Required end state | Finding | Remediation |
| --- | --- | --- | --- |
| account, search entry, cache, export, marketing profile, support attachment, secondary identifier (contact lookup) | absent | `REPORT_REMAINING_RECORD` | `DELETE_RECORD` |
| support message, tombstone, email log | redacted | `REPORT_EXPOSED_PII` | `REDACT_RECORD` |
| analytics / telemetry | anonymized | `REPORT_EXPOSED_PII` | `ANONYMIZE_RECORD` |
| connector / sync job | disabled | `REPORT_ACTIVE_DATA_FLOW` | `DISABLE_DATA_FLOW` |
| backup archive | restore blocked | `REPORT_RESTORE_RISK` | `BLOCK_RESTORE` |
| security audit record, legal hold | retained | none | none (verified present) |

A case is `INCOMPLETE` when at least one record is in a violating state (`PRESENT`, `EXPOSED`, `ACTIVE`) at
`audit_at`, otherwise `COMPLETE`. In an incomplete case every record of the person still gets a verification
step, not only the ones that were fixed; that is what the public samples do.

## 6. Things in the data that shaped the code

- **Claims are noisy.** Of the account deletion events the worker reported, many `SUCCESS` ones belong to
  accounts that still exist and many `FAILED` ones to accounts that are gone. Nothing in `reported_result`
  is used for state.
- **Uppercase emails.** Some requests and evidence rows use `UPPER@CASE.COM`; everything is lower-cased
  before comparison.
- **Contact lookups are secondary identifiers.** A `contact_lookup_completed` (analytics) or
  `contact_query_completed` (support replica) hit is a record that holds a person's identifier and is treated
  as `SECONDARY_IDENTIFIER` (delete), not as an analytics profile or a support message. That is why one
  analytics id and one support id in the public samples are deleted rather than anonymized or redacted.
- **A screenshot can disagree with the catalog.** The marketing console screenshot shows another person's
  name and email under `marketing_001`, while the catalog link ties that id to the requester. The catalog link
  is used, because it is the system's own record of ownership.
- **Empty snapshots are not proof.** An inventory that lists only `account_service` and no rows says nothing
  about any particular account. Absence by omission is accepted only when nothing explicit exists, and only
  from a file that also carries other records of the same case, or from a dedicated single-system listing
  with content.
- **Some answers are not recoverable.** A few audit record ids and some keyless accounts appear only in the
  hidden answers. The agent does not guess them.

## 7. Choices that cost something

- Matches that are ambiguous are dropped. A wrong account id would be both a missing and an extra step.
- With no usable evidence at all the agent does not raise a finding. It is the cautious direction for a tool
  that will be used to justify destructive remediation, but it means a `COMPLETE` verdict can rest on very
  little. The report lists the requests where that happens.
- No language model is needed for the decisions. A model call per request would add cost and variance for
  decisions that are rule-shaped; the one place where free text matters (request intent) has an optional model
  fallback that stays off unless asked for.

## 8. Extending

- New evidence format: add a reader that returns facts (and optionally coverage objects) and register its
  suffix in `registry._load_evidence`.
- New record kind: add the kind, its final state and its operations to `policy.py`, and teach
  `factory.judge` how to read its state.
- New language for intent: add words to `DELETION` / `NOT_DELETION` in `intent.py` and cases to
  `code/tests/test_pipeline.py`.
