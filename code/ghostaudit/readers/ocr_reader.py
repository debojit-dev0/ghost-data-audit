"""Screenshots and PDFs.

Text is pulled out once (rapidocr for the console screenshots, PyMuPDF for the
PDF documents) and stored in code/cache/ocr_text.json so later runs skip the OCR.
Delete the cache or run `python code/main.py --refresh-ocr` to extract again.
"""

import json
import re

from .. import policy as P
from ..factory import harvest
from ..model import ACTIVE, EXPOSED, Fact, PRESENT, REDACTED, RETAINED
from ..util import CACHE_DIR, RID_RE

CACHE_FILE = CACHE_DIR / "ocr_text.json"

# (filename fragment) -> (kind, state, single-subject document?)
DOC_RULES = [
    ("account_admin_console", P.ACCOUNT, PRESENT, False),
    ("analytics_profile_view", P.ANALYTICS, EXPOSED, False),
    ("backup_restore_console", P.BACKUP, ACTIVE, False),
    ("connector_management_console", P.DATA_FLOW, ACTIVE, False),
    ("customer_export_console", P.EXPORT, PRESENT, False),
    ("deleted_account_reference", P.TOMBSTONE, REDACTED, False),
    ("marketing_profile_console", P.MARKETING, PRESENT, False),
    ("object_storage_browser", P.OBJECT, PRESENT, False),
    ("search_index_inspector", P.SEARCH, PRESENT, False),
    ("security_audit_explorer", P.AUDIT, RETAINED, False),
    ("support_ticket_console", P.SUPPORT_MESSAGE, EXPOSED, False),
    ("account_history_report", P.EXPORT, PRESENT, True),
    ("delivery_correction_attachment", P.SUPPORT_ATTACHMENT, PRESENT, True),
    ("security_retention_extract", P.AUDIT, RETAINED, True),
]

PREFIX_FOR_KIND = {
    P.ACCOUNT: "account", P.ANALYTICS: "analytics", P.BACKUP: "backup", P.DATA_FLOW: "data_flow",
    P.EXPORT: "export", P.MARKETING: "marketing", P.OBJECT: "object", P.SEARCH: "search",
    P.AUDIT: "audit_record", P.SUPPORT_MESSAGE: "support", P.SUPPORT_ATTACHMENT: "support",
    P.TOMBSTONE: "tombstone",
}

_FIX_DIGITS = re.compile(r"\b((?:account|search|support|analytics|export|marketing|data_flow|backup|audit_record|"
                         r"tombstone|object)_)([0-9oOlI]{1,6})\b")


def _fix(match):
    digits = match.group(2).translate(str.maketrans("oOlI", "0011"))
    return match.group(1) + digits


def normalise(text):
    return _FIX_DIGITS.sub(_fix, text)


def extract_text(abs_path):
    """Run the OCR / PDF text extraction for a single file."""
    if abs_path.suffix.lower() == ".pdf":
        import pymupdf as fitz  # PyMuPDF
        with fitz.open(abs_path) as doc:
            return "\n".join(page.get_text() for page in doc)
    from rapidocr_onnxruntime import RapidOCR
    engine = RapidOCR()
    result, _ = engine(str(abs_path))
    rows = sorted(((b[0][1], b[0][0], t) for b, t, _c in (result or [])))
    return "\n".join(t for _y, _x, t in rows)


def load_cache():
    if CACHE_FILE.exists():
        return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    return {}


def save_cache(cache):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_FILE.write_text(json.dumps(cache, indent=1, ensure_ascii=False, sort_keys=True), encoding="utf-8")


def read_ocr(file, abs_path, cache, link_labels):
    """Facts for one screenshot / PDF.

    link_labels is a list of (rid, label) pairs from the data-catalog link
    events; a console that shows a label (user_17, NST-2026-0718-1842, a file
    name) instead of the resource id is matched through it.
    """
    rel = str(abs_path.relative_to(abs_path.parents[1]))
    if rel not in cache:
        try:
            cache[rel] = extract_text(abs_path)
        except ImportError:
            print(f"  ! no cached text for {rel} and no OCR library installed")
            return [], []
    text = normalise(cache[rel])

    rule = next((r for r in DOC_RULES if r[0] in abs_path.name), None)
    if rule is None:
        return [], []
    _, kind, state, single = rule
    prefix = PREFIX_FOR_KIND[kind]

    rids = {m for m in RID_RE.findall(text) if m.startswith(prefix + "_")}
    for rid, label in link_labels:
        if rid.startswith(prefix + "_") and label and label in text:
            rids.add(rid)

    keys = harvest({"text": text})[0] if single else frozenset()
    facts = [Fact(file_id=file.file_id, when=file.captured_at, captured_at=file.captured_at, rid=rid,
                  kind=kind, state=state, keys=keys, origin=file.origin) for rid in sorted(rids)]
    return facts, []
