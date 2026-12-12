# Evaluation report

How to reproduce everything below:

```bash
python3 code/main.py --samples
python3 code/evaluation/main.py --pred code/evaluation/sample_predictions.csv -v   # sample metrics + every miss
python3 code/evaluation/main.py --custom                                           # extra cases
python3 code/main.py && python3 -m unittest discover -s code/tests -v              # output invariants
```

## 1. What was measured, and what that number is worth

The only labelled data are the 32 public samples (`dataset/sample_output.csv`). I used them while building
the rules, so the figures below are **in-sample**. They show that the rules are internally consistent and where
the remaining gaps are; they are not an estimate of accuracy on the 518 evaluation requests. For those there is
no reference, so the report only checks format and invariants (section 5), and the known gaps (section 7).

## 2. Sample results

| Measure | Definition | Result |
| --- | --- | --- |
| Case-level status accuracy | `deletion_status` equal to the reference | **32 / 32 = 100.0 %** |
| Row exact match | status and the whole `steps_json` array equal | 29 / 32 = 90.6 % |
| Step-level accuracy | steps matched on all six content fields, over max(predicted, reference) steps per case | 190 / 193 = 98.4 % |
| Field-level accuracy | field by field (`step_no`, phase, system, resource, operation, state, evidence) with steps aligned by position | 1306 / 1351 = 96.7 % |
| Sequence accuracy | the ordered list of (operation, resource) identical | 29 / 32 = 90.6 % |

By status: 22 `INCOMPLETE`, 10 `COMPLETE`, 0 `NOT_APPLICABLE` in the samples (all 32 sample requests are
real deletion requests); all three classes are exercised by the 518 requests (347 / 161 / 10).

### The three samples that differ

| Case | Missing step | Why it cannot be derived from the supplied data |
| --- | --- | --- |
| `case_18` | `VERIFY_RECORD_PRESENT audit_record_6645` | the id does not occur in any evidence file, activity row or audit-log row |
| `case_20` | `VERIFY_RECORD_PRESENT audit_record_5569` | same |
| `case_23` | `VERIFY_RECORD_ABSENT account_410` | three failed account deletions sit in the same window as three requests with the same report time and status; the account carries no identifier anywhere. Picking one would be a one-in-three guess, so the agent leaves it out |

Everything else in those three rows matches (statuses, findings, remediation, other verifications, evidence ids).

## 3. How the score got there

Each line is one full run over the samples. The changes are what the previous run's misses led to.

| Run | Status | Exact rows | Steps | What changed before this run |
| --- | --- | --- | --- | --- |
| 1 | 93.8 % | 28.1 % | 75.6 % | first pipeline: facts from every file, latest observation wins, omission in any snapshot counts as "gone" |
| 2 | 96.9 % | 71.9 % | 92.8 % | explicit evidence now beats omission; evidence older than `requested_at` ignored; keyless accounts / profiles recovered from the deletion worker's events around the report time |
| 3 | 100 % | 71.9 % | 94.8 % | request intent: "confirm that the profile is gone" and similar verification requests no longer mislabelled `NOT_APPLICABLE`; empty single-system snapshots no longer prove absence; analytics orphans only offered to cases with no violation |
| 4 | 100 % | 84.4 % | 97.4 % | orphans matched one-to-one when counts agree and the event class is tightly clustered |
| 5 | 100 % | **90.6 %** | **98.4 %** | accounts matched two-against-two, using the fact that the worker's result mirrors `reported_status`; tighter time window for account events |

## 4. Extra evaluation cases

Six cases written for this project (`code/evaluation/custom_cases.py`). They reuse real people and real evidence
but change how the request is written or when it is audited, so the expected result is known from the public
samples or follows directly from the rules.

| Id | Idea | Expected | Result |
| --- | --- | --- | --- |
| `custom_01` | Access request that contains "delete" and "remove" but says it is not asking for deletion | `NOT_APPLICABLE`, `[]` | pass |
| `custom_02` | `case_16` with the email typed in capitals (real evidence rows do this) | identical to `case_16`'s reference | pass |
| `custom_03` | `case_10` using the *middle* address of a user who changed email twice | identical to `case_10`'s reference | pass |
| `custom_04` | `case_24` re-written as a Korean request | identical to `case_24`'s reference | pass |
| `custom_05` | A different customer whose search document sits beside Jonas Berg's in the same snapshot | `INCOMPLETE`, reports `search_8814`, never mentions Jonas Berg's `search_001` / `account_006` | pass |
| `custom_06` | `case_09` audited 37 minutes before the inventory that proves the restore risk was captured | that inventory (`evidence_93`) must not be cited | pass |

6 / 6 pass. `custom_06` is also a reminder of a limit: with no usable evidence the agent says `COMPLETE`
with the few steps it can support, rather than inventing a finding (section 7).

While writing these a bug in the test harness itself showed up: the first version reused one `want` variable in
several closures, so three checks compared against the wrong reference. They were reported as failures of the
agent until the closures were bound properly. Another early failure of `custom_05` was caused by giving the case
a `requested_at` after the evidence it relied on; the agent was right to treat that evidence as older than the
request.

## 5. Output checks on the 518 requests

`code/tests/test_pipeline.py` (9 tests, all passing) verifies on the generated `output.csv`:

- exactly 518 rows, one per `case_id`, sorted;
- `steps_json` is valid JSON, numbered 1..n, phases in `FINDING` -> `REMEDIATION` -> `VERIFICATION` order;
- every (phase, operation, state) triple is one of the 15 allowed;
- inside a phase the order is operation order, then `system_id`, then `resource_id`;
- findings always cite evidence, remediation and verification steps of incomplete cases never do;
- **no cited file was captured after the case's `audit_at`** (checked against the manifest);
- `COMPLETE` rows contain only verification steps, `INCOMPLETE` rows contain all three phases, `NOT_APPLICABLE`
  rows are `[]`.

It also checks the intent rules on a list of deletion and non-deletion sentences in six languages, and that the
sample statuses all match.

Distribution of the final file: 347 `INCOMPLETE`, 161 `COMPLETE`, 10 `NOT_APPLICABLE`; 3,172 steps in total
(707 findings, 707 remediation, 1,758 verification). The 10 `NOT_APPLICABLE` rows match, by count, the ten
`CLASSIFY_REQUEST ... non-deletion` events in the activity stream, and all ten are plainly access, correction
or marketing requests when read.

## 6. Failures found and what was done about them

1. **Absence by omission over-trusted.** Run 1 treated a missing row in any snapshot as proof the record was
   gone, so a snapshot from a different batch could erase a real finding (`case_05`, `case_27`). Fixed: explicit
   observations always win; omission is used only when nothing explicit exists, and then only from a file that
   shares other records with the case or from a dedicated single-system listing that has content.
2. **Verification requests read as non-deletion.** `case_26` asks the team to *check* that the profile is gone;
   the first lexicon only knew action verbs, so it came out `NOT_APPLICABLE`. Fixed, with tests.
3. **Stale and not-yet-existing records.** Old screenshots of a previous account and later-created records leaked
   into requests they do not belong to (`case_07`, `case_17`, and the earlier requests of the three users who
   have two). Fixed with the `requested_at` and ten-days-after-`audit_at` rules.
4. **Records with no identifier.** Anonymized profiles and deleted accounts cannot be matched by value.
   Recovered through the worker's events and the status-to-result mirror; deliberately conservative where the
   match is not forced.
5. **Contact lookups.** An analytics-system hit that is a contact lookup is a secondary identifier, not an
   analytics profile; the support replica's contact index entry likewise. This turns an `ANONYMIZE` / `REDACT`
   into a `DELETE`, as in the samples.

## 7. Known gaps in the submitted `output.csv`

Counted over the 508 requests that are real deletion requests:

- 34 have no account verification step because the account has no identifier in any file and the match
  against the deletion worker's events is not unique.
- 107 have no audit-record step. Where the id is in the evidence it is found; the samples show cases where it
  is not in any participant file.
- Requests in blocks of three that share one report time are the hardest: all three accounts look alike and the
  retained legal-hold record that belongs to one of them is not attributable. These come out with fewer steps
  than a full reference would.
- A `COMPLETE` verdict can rest on a small number of steps if the only evidence for a record is a snapshot that
  proves one thing (for example an account lookup). The agent does not claim anything it cannot cite.
- Several screenshots show an identity that does not match the catalog link (the marketing console). The catalog
  link was trusted; if that is wrong, the request involved (`case_63`) is the one affected.

## 8. Limits of this evaluation

- In-sample numbers (section 1).
- The extra cases are re-phrasings and re-timings of real cases, which tests robustness but not new families.
- There is no labelled data for the hand-built "screenshot" requests (roughly cases 33-64); their output follows the same
  rules but was only reviewed by reading, not scored.
