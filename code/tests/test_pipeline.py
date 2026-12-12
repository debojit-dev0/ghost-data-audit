"""Checks that do not need the hidden answers.

    python3 -m unittest discover -s code/tests -v

The invariants test reads the output.csv produced by `python3 code/main.py`,
so run the agent first.
"""

import csv
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))

from ghostaudit.auditor import Auditor            # noqa: E402
from ghostaudit.intent import requests_deletion   # noqa: E402
from ghostaudit.registry import read_csv          # noqa: E402
from ghostaudit.steps import build_steps          # noqa: E402

PHASE_ORDER = ["FINDING", "REMEDIATION", "VERIFICATION"]
ALLOWED = {
    ("FINDING", "REPORT_REMAINING_RECORD", "PRESENT"), ("FINDING", "REPORT_EXPOSED_PII", "PRESENT"),
    ("FINDING", "REPORT_ACTIVE_DATA_FLOW", "ACTIVE"), ("FINDING", "REPORT_RESTORE_RISK", "ACTIVE"),
    ("REMEDIATION", "DISABLE_DATA_FLOW", "DISABLED"), ("REMEDIATION", "BLOCK_RESTORE", "BLOCKED"),
    ("REMEDIATION", "DELETE_RECORD", "ABSENT"), ("REMEDIATION", "REDACT_RECORD", "REDACTED"),
    ("REMEDIATION", "ANONYMIZE_RECORD", "ANONYMIZED"),
    ("VERIFICATION", "VERIFY_RECORD_ABSENT", "ABSENT"), ("VERIFICATION", "VERIFY_RECORD_PRESENT", "PRESENT"),
    ("VERIFICATION", "VERIFY_RECORD_REDACTED", "REDACTED"), ("VERIFICATION", "VERIFY_RECORD_ANONYMIZED", "ANONYMIZED"),
    ("VERIFICATION", "VERIFY_DATA_FLOW_DISABLED", "DISABLED"), ("VERIFICATION", "VERIFY_RESTORE_BLOCKED", "BLOCKED"),
}
FIELDS = {"step_no", "phase", "system_id", "resource_id", "operation", "state", "evidence_id"}


class OutputInvariants(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = ROOT / "output.csv"
        if not path.exists():
            raise unittest.SkipTest("run python3 code/main.py first")
        with open(path, newline="", encoding="utf-8") as fh:
            cls.rows = list(csv.DictReader(fh))
        cls.requests = {r["case_id"]: r for r in read_csv("deletion_requests.csv")}
        cls.manifest = {r["file_id"]: r for r in read_csv("evidence_files.csv")}

    def test_one_row_per_request_sorted(self):
        ids = [r["case_id"] for r in self.rows]
        self.assertEqual(len(ids), 518)
        self.assertEqual(set(ids), set(self.requests))
        key = lambda c: int(c.rpartition("_")[2])
        self.assertEqual(ids, sorted(ids, key=key))

    def test_steps_are_well_formed(self):
        for row in self.rows:
            steps = json.loads(row["steps_json"])
            self.assertIn(row["deletion_status"], {"COMPLETE", "INCOMPLETE", "NOT_APPLICABLE"})
            if row["deletion_status"] == "NOT_APPLICABLE":
                self.assertEqual(steps, [])
                continue
            self.assertTrue(steps, row["case_id"])
            self.assertEqual([s["step_no"] for s in steps], list(range(1, len(steps) + 1)))
            phases = [PHASE_ORDER.index(s["phase"]) for s in steps]
            self.assertEqual(phases, sorted(phases), row["case_id"])
            for s in steps:
                self.assertEqual(set(s), FIELDS)
                self.assertIn((s["phase"], s["operation"], s["state"]), ALLOWED)

    def test_evidence_rules(self):
        for row in self.rows:
            audit_at = self.requests[row["case_id"]]["audit_at"]
            status = row["deletion_status"]
            for s in json.loads(row["steps_json"]):
                ev = s["evidence_id"]
                if s["phase"] == "REMEDIATION" or (s["phase"] == "VERIFICATION" and status == "INCOMPLETE"):
                    self.assertEqual(ev, "", row["case_id"])
                if s["phase"] == "FINDING":
                    self.assertTrue(ev, row["case_id"])
                if ev:
                    captured = self.manifest[ev]["captured_at"]
                    self.assertLessEqual(captured, audit_at, f"{row['case_id']} cites {ev} captured after audit_at")

    def test_incomplete_has_a_finding_and_complete_has_none(self):
        for row in self.rows:
            phases = {s["phase"] for s in json.loads(row["steps_json"])}
            if row["deletion_status"] == "INCOMPLETE":
                self.assertEqual(phases, set(PHASE_ORDER), row["case_id"])
            if row["deletion_status"] == "COMPLETE":
                self.assertEqual(phases, {"VERIFICATION"}, row["case_id"])

    def test_within_phase_ordering(self):
        from ghostaudit import policy as P
        orders = {"FINDING": P.FINDING_ORDER, "REMEDIATION": P.REMEDIATION_ORDER, "VERIFICATION": P.VERIFICATION_ORDER}
        for row in self.rows:
            steps = json.loads(row["steps_json"])
            for phase, order in orders.items():
                keys = [(order.index(s["operation"]), s["system_id"], s["resource_id"]) for s in steps if s["phase"] == phase]
                self.assertEqual(keys, sorted(keys), row["case_id"])


class IntentRules(unittest.TestCase):
    def test_deletion_requests(self):
        for text in [
            "Please delete this account and its personal data.",
            "Solicito la eliminación permanente de la cuenta asociada a este correo.",
            "このメールアドレスに関連するアカウントの完全な削除を依頼します。",
            "이 이메일 주소에 연결된 계정의 영구 삭제를 요청합니다.",
            "I closed my account, but an old “download your data” link still works. Please delete that export file as well.",
            "Can you verify that my account was deleted?",
        ]:
            self.assertTrue(requests_deletion(text), text)

    def test_non_deletion_requests(self):
        for text in [
            "Please stop the promotional emails. I still need the account and my order history, so I am not asking for deletion.",
            "I'd like to download my account information in a portable format. Please keep the account as it is.",
            "My surname is misspelled on the account. Can you correct it without removing any of my records?",
            "Please remove me from marketing lists only. I still want receipts and service messages for this account.",
            "I still use it, so please don't delete or change anything.",
        ]:
            self.assertFalse(requests_deletion(text), text)


class SampleAnswers(unittest.TestCase):
    """The public samples are the closest thing to a regression suite."""

    @classmethod
    def setUpClass(cls):
        cls.auditor = Auditor()
        with open(ROOT / "dataset" / "sample_output.csv", newline="", encoding="utf-8") as fh:
            cls.expected = {r["case_id"]: r for r in csv.DictReader(fh)}
        cls.samples = read_csv("sample_deletion_requests.csv")

    def test_status_matches_every_sample(self):
        for case in self.samples:
            result = self.auditor.audit(case)
            self.assertEqual(result.status, self.expected[case["case_id"]]["deletion_status"], case["case_id"])

    def test_most_samples_match_step_for_step(self):
        exact = 0
        for case in self.samples:
            steps = build_steps(self.auditor.audit(case))
            if steps == json.loads(self.expected[case["case_id"]]["steps_json"]):
                exact += 1
        self.assertGreaterEqual(exact, 28)


if __name__ == "__main__":
    unittest.main()
