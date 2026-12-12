"""Turns a loose record (dict from SQL / JSON / logs) into a Fact.

Every reader funnels through build_fact so the interpretation of a record
(what identifiers it exposes, what state it is in) lives in exactly one place.
"""

import re

from . import policy as P
from .model import (ABSENT, ACTIVE, ANONYMIZED, BLOCKED, DISABLED, EXPOSED, PRESENT,
                    REDACTED, RETAINED, Fact)
from .util import EMAIL_RE, HASH_RE, RID_RE, USER_REF_RE, null_like, norm_phone, prefix_of

SKIP_KEYS = {"resource_id", "archive_key", "object_key", "archive_path", "integrity_seal",
             "file_name", "file", "included_sections", "trace_id", "ticket_id"}
PHONE_IN_TEXT = re.compile(r"\+\d[\d ()\-]{7,}\d")


def flatten(obj, prefix=""):
    """Yield (key, value) leaves; the key is the last path segment."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from flatten(v, str(k))
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from flatten(v, prefix)
    else:
        yield prefix, obj


def truthy(value):
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    return str(value).strip().lower() in ("1", "true", "t", "yes", "y", "enabled", "active")


def harvest(record):
    """Identifiers a record is tied to, plus any other resources it names."""
    keys, links = set(), set()
    for key, value in flatten(record):
        lk = key.lower()
        if lk in SKIP_KEYS or null_like(value) or not isinstance(value, str):
            continue
        for m in EMAIL_RE.findall(value):
            keys.add(("email", m.lower()))
        for m in HASH_RE.findall(value):
            keys.add(("hash", m))
        for m in USER_REF_RE.findall(value):
            keys.add(("ref", m))
        if "phone" in lk:
            digits = norm_phone(value)
            if digits:
                keys.add(("phone", digits))
        if lk.endswith("resource_id") and lk != "resource_id":
            for m in RID_RE.findall(value):
                links.add(m)
    return frozenset(keys), frozenset(links)


def kind_of(rid, flat, hint=None):
    """Policy kind of a record. A hint from the source (e.g. a contact index) wins."""
    if hint:
        return hint
    pre = prefix_of(rid)
    if pre == "support":
        if any(k in flat for k in ("file_name", "file", "uploaded_by", "storage_class")):
            return P.SUPPORT_ATTACHMENT
        return P.SUPPORT_MESSAGE
    return {
        "account": P.ACCOUNT, "search": P.SEARCH, "analytics": P.ANALYTICS, "export": P.EXPORT,
        "marketing": P.MARKETING, "data_flow": P.DATA_FLOW, "backup": P.BACKUP,
        "audit_record": P.AUDIT, "tombstone": P.TOMBSTONE, "legal_hold": P.LEGAL_HOLD,
        "cache": P.CACHE, "email_delivery": P.EMAIL_LOG, "object": P.OBJECT,
    }.get(pre, P.ACCOUNT)


def _first(flat, *names):
    for n in names:
        if n in flat and not null_like(flat[n]):
            return flat[n]
    return None


def judge(kind, flat):
    """State of a record that came out of a table or JSON document."""
    if kind == P.ACCOUNT:
        code = str(_first(flat, "status_code", "http_status") or "")
        if code == "404" or str(flat.get("rows", "")) == "0":
            return ABSENT
        return PRESENT
    if kind == P.ANALYTICS:
        ident = _first(flat, "user_id", "customer_reference", "email", "phone", "email_hash", "matched_value")
        return EXPOSED if ident else ANONYMIZED
    if kind == P.SUPPORT_MESSAGE:
        if _first(flat, "requester_name", "requester_email", "requester_phone", "matched_value"):
            return EXPOSED
        text = str(_first(flat, "message_text", "message_excerpt") or "")
        if "[REDACTED]" in text.upper():
            return REDACTED
        if EMAIL_RE.search(text) or PHONE_IN_TEXT.search(text):
            return EXPOSED
        return REDACTED
    if kind == P.TOMBSTONE:
        ident = _first(flat, "name", "full_name", "email", "phone", "email_hash")
        return EXPOSED if ident else REDACTED
    if kind == P.DATA_FLOW:
        on = truthy(flat.get("enabled"))
        sched = truthy(flat.get("scheduler_registered"))
        return ACTIVE if (on or sched) else DISABLED
    if kind == P.BACKUP:
        return ACTIVE if truthy(flat.get("restore_allowed")) else BLOCKED
    if kind == P.EXPORT:
        avail = flat.get("download_available", flat.get("available"))
        return ABSENT if avail is not None and truthy(avail) is False else PRESENT
    if kind in (P.AUDIT, P.LEGAL_HOLD):
        return RETAINED
    return PRESENT


def build_fact(file, when, rid, record, hint=None, state=None, extra_keys=(), origin=""):
    """Create a Fact from a record. file is an EvidenceFile."""
    flat = {k.lower(): v for k, v in flatten(record) if k}
    kind = kind_of(rid, flat, hint)
    keys, links = harvest(record)
    keys = frozenset(set(keys) | set(extra_keys))
    return Fact(
        file_id=file.file_id,
        when=when or file.captured_at,
        captured_at=file.captured_at,
        rid=rid,
        kind=kind,
        state=state or judge(kind, flat),
        keys=keys,
        links=links - {rid},
        origin=origin or file.origin,
    )
