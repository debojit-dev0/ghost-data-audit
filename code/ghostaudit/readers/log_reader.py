"""Service logs in the several dialects the observability export uses.

A lookup shows up as a *_started line that carries the key (email, hash,
user ref, phone) and a *_completed line that carries the resource id and the
outcome. They are tied together by trace id, so facts are built per trace.
"""

import json
import re
from collections import defaultdict

from .. import policy as P
from ..factory import build_fact, harvest, truthy
from ..model import ABSENT, ACTIVE, ANONYMIZED, BLOCKED, DISABLED, EXPOSED, PRESENT, REDACTED, RETAINED
from ..util import null_like, norm_phone
from .ledger import ledger_fact

KV = re.compile(r'(\w+)=("(?:[^"\\]|\\.)*"|\S+)')
SYSLOG = re.compile(r"^<\d+>\d+ \S+ (\S+) (\S+) - - (.*)$")
BRACKET = re.compile(r"^\[(\w+)\] \[([\w\-]+)\] \[([\w\-]+)\] (\w+): ?(.*)$")
PIPE = re.compile(r"^(\w+) \| ([\w\-]+) \| ([\w\-]+) \| (\w+) \| ?(.*)$")
PHONE_VALUE = re.compile(r"^\+[\d ()\-]{7,}$")


def _kv(text):
    out = {}
    for k, v in KV.findall(text):
        if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
            v = v[1:-1].replace('\\"', '"')
        out[k] = v
    return out


def parse_line(line):
    line = line.rstrip("\n")
    if not line.strip():
        return None
    ts, _, rest = line.partition(" ")
    rest = rest.strip()
    rec = {"ts": ts, "service": "", "trace": "", "event": "", "kv": {}}
    if rest.startswith("{"):
        try:
            d = json.loads(rest)
        except ValueError:
            return None
        rec["service"] = d.get("service") or d.get("logger", "")
        rec["trace"] = d.get("trace_id", "")
        rec["event"] = d.get("event", "")
        rec["kv"] = {k: ("" if v is None else str(v)) for k, v in d.items()}
        return rec
    m = SYSLOG.match(rest)
    if m:
        rec["service"], rec["trace"] = m.group(1), m.group(2)
        rec["kv"] = _kv(m.group(3))
        rec["event"] = rec["kv"].get("event", "")
        return rec
    m = BRACKET.match(rest)
    if m:
        rec["service"], rec["trace"], rec["event"] = m.group(2), m.group(3), m.group(4)
        rec["kv"] = _kv(m.group(5))
        return rec
    m = PIPE.match(rest)
    if m:
        rec["service"], rec["trace"], rec["event"] = m.group(2), m.group(3), m.group(4)
        rec["kv"] = _kv(m.group(5))
        return rec
    kv = _kv(rest)
    if "message" in kv and "requestId" in kv:      # cloud runtime export
        inner = _kv(kv["message"])
        rec["service"], rec["trace"] = kv.get("function", ""), kv.get("requestId", "")
        rec["kv"] = {**inner}
        rec["event"] = inner.get("event", "")
        return rec
    rec["service"] = kv.get("service", "")
    rec["trace"] = kv.get("trace_id", "")
    rec["event"] = kv.get("event", "")
    rec["kv"] = kv
    return rec


def _event_fact(file, rec, trace_keys):
    """Fact for a terminal event, or None when the event is plumbing."""
    ev, kv, ts = rec["event"], rec["kv"], rec["ts"]
    rid = kv.get("resource_id")
    if ev == "record_lookup":
        return ledger_fact(file, ts, rid, kv.get("record_type", ""), kv.get("result", ""), kv.get("subject_reference", ""))
    if not rid:
        return None

    def mk(kind, state, hint_record=None):
        extra = set(trace_keys)
        return build_fact(file, ts, rid, hint_record if hint_record is not None else {}, hint=kind,
                          state=state, extra_keys=extra)

    if ev == "profile_lookup_completed":
        gone = kv.get("rows") == "0" or kv.get("http_status") == "404"
        return mk(P.ACCOUNT, ABSENT if gone else PRESENT)
    if ev == "index_query_completed":
        return mk(P.SEARCH, ABSENT if kv.get("result") == "miss" else PRESENT)
    if ev == "message_pii_scan":
        return mk(P.SUPPORT_MESSAGE, EXPOSED, {"matched": kv.get("matched_value")})
    if ev == "attachment_pii_scan":
        return mk(P.SUPPORT_ATTACHMENT, PRESENT, {"matched": kv.get("matched_value")})
    if ev == "message_read":
        redacted = "[REDACTED]" in kv.get("message_text", "").upper()
        return mk(P.SUPPORT_MESSAGE, REDACTED if redacted else EXPOSED, {"s": kv.get("subject_ref")})
    if ev == "support_ticket_read_completed":
        return build_fact(file, ts, rid, {k: v for k, v in kv.items() if k != "event"}, hint=P.SUPPORT_MESSAGE,
                          extra_keys=set(trace_keys))
    if ev in ("analytics_profile_read", "analytics_profile_read_completed", "analytics_identity_scan"):
        ident = [kv.get(k) for k in ("email", "phone", "email_hash", "customer_reference", "matched_value")]
        direct = kv.get("direct_identifiers")
        exposed = any(not null_like(v) for v in ident) or (direct not in (None, "", "0"))
        return mk(P.ANALYTICS, EXPOSED if exposed else ANONYMIZED, {k: v for k, v in kv.items() if k != "event"})
    if ev in ("export_download_check_completed", "export_metadata_read_completed"):
        return mk(P.EXPORT, PRESENT if truthy(kv.get("available")) else ABSENT, {"o": kv.get("owner_email")})
    if ev in ("connector_config_loaded", "connector_heartbeat", "connector_config_read_completed"):
        on = truthy(kv.get("enabled")) or truthy(kv.get("scheduler_registered"))
        return mk(P.DATA_FLOW, ACTIVE if on else DISABLED,
                  {k: v for k, v in kv.items() if k in ("customer_email", "customer_reference", "correlation_key")})
    if ev == "restore_candidate_evaluated":
        live = truthy(kv.get("eligible")) and not truthy(kv.get("deletion_block"))
        return mk(P.BACKUP, ACTIVE if live else BLOCKED)
    if ev == "restore_authorization_completed":
        return mk(P.BACKUP, BLOCKED if kv.get("decision") == "deny" else ACTIVE)
    if ev == "restore_policy_read_completed":
        live = truthy(kv.get("restore_allowed")) and truthy(kv.get("archive_present", "true")) is not False
        return mk(P.BACKUP, ACTIVE if live else BLOCKED,
                  {k: v for k, v in kv.items() if k in ("customer_email", "customer_reference")})
    if ev == "audit_record_read_completed":
        return mk(P.AUDIT, RETAINED)
    if ev == "retained_order_loaded":
        return mk(P.LEGAL_HOLD, RETAINED)
    if ev in ("contact_lookup_completed", "contact_query_completed"):
        return mk(P.SECONDARY_ID, PRESENT if kv.get("rows", "1") != "0" else ABSENT)
    return None


def read_log(file, abs_path):
    records = []
    for line in abs_path.read_text(encoding="utf-8", errors="replace").splitlines():
        rec = parse_line(line)
        if rec and rec["event"]:
            records.append(rec)

    by_trace = defaultdict(list)
    for rec in records:
        by_trace[rec["trace"] or f"_{id(rec)}"].append(rec)

    facts = []
    for trace, group in by_trace.items():
        # identifiers named anywhere in the trace belong to every resource in it
        pool = {}
        for rec in group:
            for k, v in rec["kv"].items():
                if k in ("resource_id", "trace_id", "event", "instance", "pod", "region", "service"):
                    continue
                pool[f"{rec['event']}.{k}"] = v
                if isinstance(v, str) and PHONE_VALUE.match(v):
                    pool[f"{rec['event']}.{k}_phone"] = v
        keys, _ = harvest(pool)
        keys = set(keys)
        for k, v in pool.items():
            if k.endswith("_phone"):
                digits = norm_phone(v)
                if digits:
                    keys.add(("phone", digits))
        for rec in group:
            fact = _event_fact(file, rec, keys)
            if fact:
                facts.append(fact)
    return facts, []
