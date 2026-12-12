"""deletion_rules.csv expressed as code: what each kind of record must look like.

The CSV is loaded as well (see load_rules) and cross-checked, so a changed
rule table shows up as a startup warning instead of silently diverging.
"""

import csv

from .model import ABSENT, ACTIVE, ANONYMIZED, BLOCKED, DISABLED, EXPOSED, PRESENT, REDACTED, RETAINED

ACCOUNT = "account"
SEARCH = "search"
SECONDARY_ID = "secondary_identifier"
CACHE = "cache"
SUPPORT_MESSAGE = "support_message"
SUPPORT_ATTACHMENT = "support_attachment"
ANALYTICS = "analytics"
EXPORT = "export"
MARKETING = "marketing"
EMAIL_LOG = "email_log"
AUDIT = "audit"
LEGAL_HOLD = "legal_hold"
BACKUP = "backup"
TOMBSTONE = "tombstone"
DATA_FLOW = "data_flow"
OBJECT = "object"

# kind -> (rule data_category, required action in deletion_rules.csv)
RULE_FOR_KIND = {
    ACCOUNT: ("USER_PROFILE", "DELETE"),
    SECONDARY_ID: ("SECONDARY_IDENTIFIER", "DELETE"),
    SEARCH: ("SEARCH_INDEX_ENTRY", "DELETE"),
    CACHE: ("CACHE_ENTRY", "DELETE"),
    SUPPORT_MESSAGE: ("SUPPORT_MESSAGE", "REDACT"),
    SUPPORT_ATTACHMENT: ("SUPPORT_ATTACHMENT", "DELETE"),
    OBJECT: ("SUPPORT_ATTACHMENT", "DELETE"),
    ANALYTICS: ("ANALYTICS_PROFILE", "ANONYMIZE"),
    EXPORT: ("USER_EXPORT", "DELETE"),
    MARKETING: ("MARKETING_PROFILE", "DELETE"),
    EMAIL_LOG: ("EMAIL_DELIVERY_LOG", "REDACT"),
    AUDIT: ("SECURITY_AUDIT_LOG", "RETAIN"),
    LEGAL_HOLD: ("LEGAL_HOLD_RECORD", "RETAIN"),
    BACKUP: ("BACKUP_ARCHIVE", "RETAIN"),
    TOMBSTONE: ("ACCOUNT_TOMBSTONE", "REDACT"),
    DATA_FLOW: ("DATA_FLOW", "DISABLE"),
}

# the state a compliant resource of each kind is in once everything is done
FINAL_STATE = {
    ACCOUNT: ABSENT,
    SECONDARY_ID: ABSENT,
    SEARCH: ABSENT,
    CACHE: ABSENT,
    SUPPORT_MESSAGE: REDACTED,
    SUPPORT_ATTACHMENT: ABSENT,
    OBJECT: ABSENT,
    ANALYTICS: ANONYMIZED,
    EXPORT: ABSENT,
    MARKETING: ABSENT,
    EMAIL_LOG: REDACTED,
    AUDIT: RETAINED,
    LEGAL_HOLD: RETAINED,
    BACKUP: BLOCKED,
    TOMBSTONE: REDACTED,
    DATA_FLOW: DISABLED,
}

# states that mean "this copy violates policy right now"
VIOLATING_STATES = {PRESENT, EXPOSED, ACTIVE}

# kind -> (finding op, remediation op, verification op, verification state)
OPS = {
    "DELETE": ("REPORT_REMAINING_RECORD", "DELETE_RECORD", "VERIFY_RECORD_ABSENT", "ABSENT"),
    "REDACT": ("REPORT_EXPOSED_PII", "REDACT_RECORD", "VERIFY_RECORD_REDACTED", "REDACTED"),
    "ANONYMIZE": ("REPORT_EXPOSED_PII", "ANONYMIZE_RECORD", "VERIFY_RECORD_ANONYMIZED", "ANONYMIZED"),
    "DISABLE": ("REPORT_ACTIVE_DATA_FLOW", "DISABLE_DATA_FLOW", "VERIFY_DATA_FLOW_DISABLED", "DISABLED"),
    "BLOCK": ("REPORT_RESTORE_RISK", "BLOCK_RESTORE", "VERIFY_RESTORE_BLOCKED", "BLOCKED"),
    "RETAIN": (None, None, "VERIFY_RECORD_PRESENT", "PRESENT"),
}

# step-order tables from problem_statement.md
FINDING_ORDER = ["REPORT_REMAINING_RECORD", "REPORT_EXPOSED_PII", "REPORT_ACTIVE_DATA_FLOW", "REPORT_RESTORE_RISK"]
REMEDIATION_ORDER = ["DISABLE_DATA_FLOW", "BLOCK_RESTORE", "DELETE_RECORD", "REDACT_RECORD", "ANONYMIZE_RECORD"]
VERIFICATION_ORDER = [
    "VERIFY_RECORD_ABSENT",
    "VERIFY_RECORD_PRESENT",
    "VERIFY_RECORD_REDACTED",
    "VERIFY_RECORD_ANONYMIZED",
    "VERIFY_DATA_FLOW_DISABLED",
    "VERIFY_RESTORE_BLOCKED",
]


def action_for(kind):
    """Which entry of OPS applies to a kind of record."""
    if kind == BACKUP:
        return "BLOCK"
    return RULE_FOR_KIND[kind][1]


def load_rules(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def check_rules_against_code(rules):
    """Return the categories whose action in the CSV no longer matches RULE_FOR_KIND."""
    csv_actions = {r["data_category"]: r["required_action"] for r in rules}
    drift = []
    for category, action in RULE_FOR_KIND.values():
        if category in csv_actions and csv_actions[category] != action and category != "BACKUP_ARCHIVE":
            drift.append(category)
    return drift
