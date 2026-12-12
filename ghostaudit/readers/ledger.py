"""Shared vocabulary for 'record_type / result / subject' style ledgers.

Handover notes, the security ledger, the connector configuration export and
the export manifest all describe a resource with a record type and a result
token, so they share one mapping.
"""

from .. import policy as P
from ..factory import harvest
from ..model import (ABSENT, ACTIVE, ANONYMIZED, BLOCKED, DISABLED, EXPOSED, Fact, PRESENT,
                     REDACTED, RETAINED)

KIND_FOR_TYPE = {
    "USER_PROFILE": P.ACCOUNT,
    "SECONDARY_IDENTIFIER": P.SECONDARY_ID,
    "SEARCH_INDEX_ENTRY": P.SEARCH,
    "CACHE_ENTRY": P.CACHE,
    "SUPPORT_MESSAGE": P.SUPPORT_MESSAGE,
    "SUPPORT_ATTACHMENT": P.SUPPORT_ATTACHMENT,
    "ANALYTICS_PROFILE": P.ANALYTICS,
    "PRODUCT_TELEMETRY": P.ANALYTICS,
    "USER_EXPORT": P.EXPORT,
    "MARKETING_PROFILE": P.MARKETING,
    "EMAIL_DELIVERY_LOG": P.EMAIL_LOG,
    "SECURITY_AUDIT_LOG": P.AUDIT,
    "LEGAL_HOLD_RECORD": P.LEGAL_HOLD,
    "BACKUP_ARCHIVE": P.BACKUP,
    "ACCOUNT_TOMBSTONE": P.TOMBSTONE,
    "DATA_FLOW": P.DATA_FLOW,
}

RESULT_STATE = {
    "NOT_FOUND": ABSENT,
    "ABSENT": ABSENT,
    "IDENTIFIABLE": EXPOSED,
    "EXPOSED": EXPOSED,
    "ANONYMIZED": ANONYMIZED,
    "REDACTED": REDACTED,
    "ACTIVE": ACTIVE,
    "DISABLED": DISABLED,
    "BLOCKED": BLOCKED,
}


def ledger_fact(file, when, rid, record_type, result, subject):
    kind = KIND_FOR_TYPE.get(record_type.strip().upper())
    if kind is None:
        return None
    result = result.strip().upper()
    if result in RESULT_STATE:
        state = RESULT_STATE[result]
    elif kind in (P.AUDIT, P.LEGAL_HOLD):
        state = RETAINED
    else:
        state = PRESENT
    keys, links = harvest({"subject": subject})
    return Fact(file_id=file.file_id, when=when or file.captured_at, captured_at=file.captured_at,
                rid=rid, kind=kind, state=state, keys=keys, links=links, origin=file.origin)
