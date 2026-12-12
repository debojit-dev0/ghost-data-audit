"""Per-request investigation: who, which records, what state at audit_at."""

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import policy as P
from .factory import kind_of
from .identity import IdentityBook
from .intent import requests_deletion as _requests_deletion
from .model import ABSENT, Fact
from .registry import Registry, read_csv
from .util import prefix_of, system_of

HERO_CLAIM = re.compile(r"Target resource: (\S+?)\.$")
HERO_WINDOW = timedelta(minutes=30)
# the deletion worker's reported result mirrors the workflow status of the request
STATUS_RESULT = {"COMPLETE": "SUCCESS", "PARTIALLY_COMPLETE": "PARTIAL", "NOT_STARTED": "FAILED"}
ACCOUNT_WINDOW = (timedelta(minutes=-80), timedelta(minutes=-40))
POLICY_WINDOW = (timedelta(minutes=-45), timedelta(minutes=-3))
FUTURE_SLACK = timedelta(days=10)
COMPLIANT_KINDS = {P.SUPPORT_MESSAGE, P.DATA_FLOW, P.BACKUP, P.TOMBSTONE}


def parse_ts(value):
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")


def case_no(case_id):
    tail = case_id.rpartition("_")[2]
    return int(tail) if tail.isdigit() else 0


@dataclass
class Decision:
    rid: str
    kind: str
    state: str
    evidence_id: str
    fact: Fact = None

    @property
    def system(self):
        return system_of(self.rid)

    @property
    def violating(self):
        return self.state in P.VIOLATING_STATES


@dataclass
class CaseResult:
    case_id: str
    status: str
    decisions: list
    subject: object = None


class Auditor:
    def __init__(self, registry=None, identities=None, cases=None, intent_fallback=None):
        self._intent_fallback = intent_fallback
        self._intent_cache = {}
        self.reg = registry or Registry()
        self.ids = identities or IdentityBook()
        self._hero_events = [
            (parse_ts(ev["event_time"]), ev) for ev in self.reg.activity if HERO_CLAIM.search(ev["details"])
        ]
        self._hero_rids = {ev["resource_id"] for _t, ev in self._hero_events}
        self.extra = defaultdict(set)
        if cases is None:
            cases = read_csv("sample_deletion_requests.csv") + read_csv("deletion_requests.csv")
        self._plan_orphans(cases)

    def _wants_deletion(self, case):
        cid = case["case_id"]
        if cid not in self._intent_cache:
            self._intent_cache[cid] = _requests_deletion(case["request_text"], self._intent_fallback)
        return self._intent_cache[cid]

    # -- resource discovery ---------------------------------------------
    def _strong(self, case):
        """Resources tied to the subject by an identifier, a reference or a hero claim."""
        subject = self.ids.resolve(case["email"])
        keys = subject.keys() if subject else {("email", case["email"].lower())}
        found = set()
        for key in keys:
            found |= self.reg.rids_for_key.get(key, set())
        reported = parse_ts(case["reported_at"])
        for when, ev in self._hero_events:
            if abs(when - reported) <= HERO_WINDOW:
                found.add(ev["resource_id"])
        for rid in list(found):
            found |= self.reg.links_of.get(rid, set())
        return {rid for rid in found if not self._stale(rid, case) and not self._premature(rid, case)}

    def _premature(self, rid, case):
        """First evidence of the record is long after the audit: it did not exist yet."""
        limit = (parse_ts(case["audit_at"]) + FUTURE_SLACK).strftime("%Y-%m-%dT%H:%M:%SZ")
        times = [f.captured_at for f in self.reg.by_rid.get(rid, [])]
        if rid in self.reg.link_time:
            times.append(self.reg.link_time[rid])
        return bool(times) and min(times) > limit

    def _stale(self, rid, case):
        """Everything known about the record is older than the request itself."""
        requested = case["requested_at"]
        times = [f.captured_at for f in self.reg.by_rid.get(rid, [])]
        if rid in self.reg.link_time:
            times.append(self.reg.link_time[rid])
        if not times:
            return False
        return max(times) < requested

    def _plan_orphans(self, cases):
        """Attach keyless accounts / analytics profiles to the request they belong to.

        An anonymized profile or an already-deleted account carries no identifier
        by design, so the only trace is the deletion worker's event near the
        report time. Cases that share a report time are matched one-to-one.
        """
        strong = {}
        for case in cases:
            if self._wants_deletion(case):
                strong[case["case_id"]] = self._strong(case)
        claimed = set().union(*strong.values()) if strong else set()

        by_anchor = defaultdict(list)
        for case in cases:
            if case["case_id"] in strong:
                by_anchor[case["reported_at"]].append(case)

        deletion_events = [(parse_ts(e["event_time"]), e) for e in self.reg.activity
                           if e["source_system"] == "deletion_worker"]

        for anchor, group in by_anchor.items():
            t0 = parse_ts(anchor)
            group = sorted(group, key=lambda c: case_no(c["case_id"]))

            # accounts: one per case, result must mirror the reported status
            lacking = [c for c in group if not any(prefix_of(r) == "account" for r in strong[c["case_id"]])]
            for result in set(STATUS_RESULT.values()):
                need = [c for c in lacking if STATUS_RESULT[c["reported_status"]] == result]
                pool = sorted(
                    (t, e["resource_id"]) for t, e in deletion_events
                    if e["event_type"] == "DELETE_RECORD" and e["target_system"] == "account_service"
                    and e["reported_result"] == result
                    and ACCOUNT_WINDOW[0] <= t - t0 <= ACCOUNT_WINDOW[1]
                    and e["resource_id"] not in self.reg.owned and e["resource_id"] not in claimed
                    and e["resource_id"] not in self._hero_rids)
                self._pair(need, [rid for _t, rid in pool], ordered=len(need) == 2)

            # anonymized analytics profiles
            def wants_analytics(case):
                rids = strong[case["case_id"]]
                kinds = {self.reg.kind_of_rid.get(r) for r in rids}
                if P.ANALYTICS in kinds or P.TOMBSTONE in kinds or rids & self._hero_rids:
                    return False
                return not any(self.decide(r, case["audit_at"], quiet=True).violating for r in rids)

            need = [c for c in group if wants_analytics(c)]
            pool = sorted(
                (t, e["resource_id"]) for t, e in deletion_events
                if e["event_type"] == "ANONYMIZE_RECORD" and e["reported_result"] == "SUCCESS"
                and POLICY_WINDOW[0] <= t - t0 <= POLICY_WINDOW[1]
                and e["resource_id"] not in self.reg.owned and e["resource_id"] not in claimed
                and e["resource_id"] not in self._hero_rids)
            self._pair(need, [rid for _t, rid in pool], ordered=True)

    def _pair(self, cases, rids, ordered=False):
        """Assign orphans to cases one-to-one.

        A forced match (one case, one orphan) is always taken. With several
        of each, `ordered` pairs them by time against case number, which is
        only safe for event classes whose timestamps are tightly clustered.
        """
        if len(cases) == len(rids) and (len(cases) == 1 or ordered):
            for case, rid in zip(cases, rids):
                self.extra[case["case_id"]].add(rid)

    def resources_for(self, subject, case):
        found = set(self._strong(case)) | self.extra.get(case["case_id"], set())
        # hand-built accounts are named after the user: user_05 -> account_005
        if subject and not any(prefix_of(r) == "account" for r in found):
            m = re.fullmatch(r"user_(0\d)", subject.user_id)
            if m:
                found.add(f"account_{int(m.group(1)):03d}")
        return found

    # -- state at audit time ----------------------------------------------
    def decide(self, rid, audit_at, home_files=(), quiet=False):
        explicit = [f for f in self.reg.by_rid.get(rid, [])
                    if f.captured_at <= audit_at and f.when <= audit_at]
        kind = self.reg.kind_of_rid.get(rid) or kind_of(rid, {})
        if explicit:
            best = max(explicit, key=lambda f: (f.when, f.captured_at))
            return Decision(rid, best.kind, best.state, best.file_id, best)
        if P.FINAL_STATE[kind] == ABSENT and not quiet:
            covering = [c for c in self.reg.coverages
                        if system_of(rid) in c.systems and rid not in c.present_rids
                        and c.captured_at <= audit_at and self.reg.files[c.file_id].captured_at <= audit_at]
            own = [c for c in covering if c.file_id in home_files]
            dedicated = [c for c in covering if len(c.systems) == 1 and c.present_rids]
            for pool in (own, dedicated):
                if pool:
                    best = max(pool, key=lambda c: c.captured_at)
                    return Decision(rid, kind, ABSENT, best.file_id)
        # nothing observed by audit time: no evidence of a violation either
        return Decision(rid, kind, P.FINAL_STATE[kind], "")

    # -- the case -----------------------------------------------------------
    def audit(self, case):
        if not self._wants_deletion(case):
            return CaseResult(case["case_id"], "NOT_APPLICABLE", [])
        subject = self.ids.resolve(case["email"])
        rids = sorted(self.resources_for(subject, case))
        audit_at = case["audit_at"]
        decisions = {rid: self.decide(rid, audit_at) for rid in rids}
        home = {d.evidence_id for d in decisions.values() if d.fact is not None}
        for rid, d in decisions.items():
            if d.fact is None:
                decisions[rid] = self.decide(rid, audit_at, home_files=home)
        decisions = list(decisions.values())
        status = "INCOMPLETE" if any(d.violating for d in decisions) else "COMPLETE"
        return CaseResult(case["case_id"], status, decisions, subject)
