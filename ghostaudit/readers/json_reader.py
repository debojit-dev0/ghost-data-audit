"""JSON evidence: snapshot bundles, service exports, ledgers and job lists."""

import json

from ..factory import build_fact
from ..model import ABSENT, Coverage
from .ledger import ledger_fact

# keys in a service export that hold the actual records
SERVICE_COLLECTIONS = {
    "profile_lookups": "account",
    "profiles": "analytics",
    "restore_entries": "backup",
    "exports": "export",
    "connectors": "flow",
    "index_queries": "search",
    "audit_records": "audit",
    "tickets": "support",
}


def read_json(file, abs_path):
    data = json.loads(abs_path.read_text(encoding="utf-8"))
    if "snapshots" in data:
        return _bundle(file, data)
    if "service_exports" in data:
        return _service_export(file, data)
    if "records" in data and data["records"] and "record_type" in data["records"][0]:
        return _ledger(file, data)
    if "records" in data:
        return _collection(file, data)
    return [], []


def _bundle(file, data):
    facts, coverages = [], []
    for snap in data["snapshots"]:
        when = snap.get("captured_at") or file.captured_at
        rids = set()
        for rec in snap.get("records", []):
            rid = rec.get("resource_id")
            if rid:
                facts.append(build_fact(file, when, rid, rec))
                rids.add(rid)
        coverages.append(Coverage(file.file_id, when, frozenset([snap["data_store"]]), frozenset(rids)))
    return facts, coverages


def _service_export(file, data):
    facts = []
    for service, body in data["service_exports"].items():
        for name, items in body.items():
            for item in items:
                when = item.get("observed_at") or file.captured_at
                rid = item.get("resource_id")
                if not rid:
                    continue
                if name == "profile_lookups":
                    profile = item.get("profile")
                    if profile is None or item.get("status_code") == 404:
                        facts.append(build_fact(file, when, rid, {"resource_id": rid}, state=ABSENT))
                    else:
                        facts.append(build_fact(file, when, rid, {**profile, "resource_id": rid}))
                elif name == "index_queries":
                    facts.extend(_search_hits(file, when, item))
                else:
                    facts.append(build_fact(file, when, rid, item))
    return facts, []


def _search_hits(file, when, item):
    out = []
    query = item.get("query")
    hits = item.get("hits") or {}
    docs = hits.get("documents") or []
    rid = item["resource_id"]
    extra = [("email", query.lower())] if isinstance(query, str) and "@" in query else []
    if not docs or hits.get("total") == 0:
        out.append(build_fact(file, when, rid, {"resource_id": rid}, state=ABSENT, extra_keys=extra))
        return out
    for doc in docs:
        drid = doc.get("resource_id") or rid
        out.append(build_fact(file, when, drid, doc, extra_keys=extra))
    return out


def _ledger(file, data):
    facts = []
    for rec in data["records"]:
        f = ledger_fact(file, rec.get("recorded_at"), rec["resource_id"], rec["record_type"],
                        rec["result"], rec.get("subject_reference", ""))
        if f:
            facts.append(f)
    return facts, []


def _collection(file, data):
    facts, rids = [], set()
    when = data.get("captured_at") or file.captured_at
    for rec in data["records"]:
        rid = rec.get("resource_id")
        if rid:
            facts.append(build_fact(file, when, rid, rec))
            rids.add(rid)
    coverages = []
    collection = data.get("collection", "")
    if collection == "customer_export_jobs":
        coverages.append(Coverage(file.file_id, when, frozenset(["export_service"]), frozenset(rids)))
    return facts, coverages
