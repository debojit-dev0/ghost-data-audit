"""Extra evaluation cases written for this project (they are not in the public data).

Each case reuses real people and real evidence from dataset/ but changes the way
the request is phrased or written down, so the expected answer is known from
the public samples or follows from the rules without needing hidden labels.
"""

import csv
import json

from ghostaudit.registry import read_csv
from ghostaudit.util import DATASET_DIR


def _sample(case_id):
    return next(r for r in read_csv("sample_deletion_requests.csv") if r["case_id"] == case_id)


def _sample_answer(case_id):
    with open(DATASET_DIR / "sample_output.csv", newline="", encoding="utf-8") as fh:
        row = next(r for r in csv.DictReader(fh) if r["case_id"] == case_id)
    return row["deletion_status"], json.loads(row["steps_json"])


def _variant(case_id, new_id, **changes):
    case = dict(_sample(case_id))
    case["_base"] = case_id
    case["case_id"] = new_id
    case.update(changes)
    return case


def build():
    """List of (title, case dict, check(status, steps) -> (ok, note))."""
    cases = []

    # 1. an access request from a real customer, phrased with deletion-flavoured words
    case = _variant("case_05", "custom_01", request_text=(
        "Can you tell me what personal data you hold on my account? I am not asking you to delete "
        "or remove anything, I only want a copy."))
    cases.append(("Access request that mentions deleting", case,
                  lambda st, steps: (st == "NOT_APPLICABLE" and steps == [], "must be NOT_APPLICABLE with []")))

    # 2. same person, address typed in capitals (the real dataset has such rows)
    case = _variant("case_16", "custom_02", email=_sample("case_16")["email"].upper())
    want = _sample_answer("case_16")
    cases.append(("Upper-case request email", case, lambda st, steps, want=want: ((st, steps) == want, "same answer as case_16")))

    # 3. the middle address of a user who changed email twice
    case = _variant("case_10", "custom_03", email="nadia.petrescu@yahoo.com")
    want = _sample_answer("case_10")
    cases.append(("Intermediate historical email", case, lambda st, steps, want=want: ((st, steps) == want, "same answer as case_10")))

    # 4. a Korean request for the account of case_24 (account and search result still present)
    case = _variant("case_24", "custom_04", request_text=(
        "이 이메일 주소에 연결된 계정의 영구 삭제를 요청합니다. 개인정보 처리 절차에 따라 현재 및 이전 식별자를 검토해 주세요."))
    want = _sample_answer("case_24")
    cases.append(("Korean-language deletion request", case, lambda st, steps, want=want: ((st, steps) == want, "same answer as case_24")))

    # 5. a look-alike customer whose search document sits next to Jonas Berg's in the same snapshot
    case = _variant("case_06", "custom_05", email="jonas.berglund@outlook.com", requested_at="2026-09-09T06:51:00Z",
                    reported_at="2026-09-12T10:00:00Z", audit_at="2026-09-12T12:00:00Z")

    def lookalike(st, steps):
        rids = {s["resource_id"] for s in steps}
        ok = "search_001" not in rids and "account_006" not in rids and "search_8814" in rids and st == "INCOMPLETE"
        return ok, "must report search_8814 and must not touch Jonas Berg's search_001 / account_006"

    cases.append(("Look-alike customer (similar email)", case, lookalike))

    # 6. the audit time sits before the evidence that proves the problem
    case = _variant("case_09", "custom_06", audit_at="2026-09-16T08:00:00Z")

    def before_evidence(st, steps):
        cited = {s["evidence_id"] for s in steps if s["evidence_id"]}
        return "evidence_93" not in cited, "evidence_93 is captured at 08:37, after this audit_at, so it must not be cited"

    cases.append(("Evidence captured after audit_at", case, before_evidence))

    return cases
