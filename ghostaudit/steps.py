"""Turns decisions into the ordered FINDING / REMEDIATION / VERIFICATION steps."""

from . import policy as P
from .model import ACTIVE


def _step(phase, d, operation, state, evidence=""):
    return {"phase": phase, "system_id": d.system, "resource_id": d.rid,
            "operation": operation, "state": state, "evidence_id": evidence}


def _sort_key(order):
    return lambda s: (order.index(s["operation"]), s["system_id"], s["resource_id"])


def build_steps(result):
    """Steps for an audited case, numbered from 1."""
    if result.status == "NOT_APPLICABLE":
        return []

    findings, fixes, checks = [], [], []
    for d in result.decisions:
        action = P.action_for(d.kind)
        find_op, fix_op, verify_op, verify_state = P.OPS[action]
        if d.violating and find_op:
            finding_state = "ACTIVE" if d.state == ACTIVE else "PRESENT"
            findings.append(_step("FINDING", d, find_op, finding_state, d.evidence_id))
            fixes.append(_step("REMEDIATION", d, fix_op, {
                "DISABLE_DATA_FLOW": "DISABLED", "BLOCK_RESTORE": "BLOCKED", "DELETE_RECORD": "ABSENT",
                "REDACT_RECORD": "REDACTED", "ANONYMIZE_RECORD": "ANONYMIZED"}[fix_op]))
        if d.state == "ABSENT" and action == "RETAIN":
            continue            # a retained record that is gone cannot be verified as present
        evidence = d.evidence_id if result.status == "COMPLETE" else ""
        if result.status == "COMPLETE" and not evidence:
            continue            # nothing captured by audit_at proves this record's state
        checks.append(_step("VERIFICATION", d, verify_op, verify_state, evidence))

    findings.sort(key=_sort_key(P.FINDING_ORDER))
    fixes.sort(key=_sort_key(P.REMEDIATION_ORDER))
    checks.sort(key=_sort_key(P.VERIFICATION_ORDER))

    steps = findings + fixes + checks
    for i, s in enumerate(steps, 1):
        s["step_no"] = i
    return steps
