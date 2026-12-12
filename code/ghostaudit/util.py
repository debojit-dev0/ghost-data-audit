"""Small helpers shared by the readers and the auditor."""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DATASET_DIR = REPO_ROOT / "dataset"
CACHE_DIR = REPO_ROOT / "code" / "cache"

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
HASH_RE = re.compile(r"\b[0-9a-f]{64}\b")
USER_REF_RE = re.compile(r"\buser_\d+\b")
RID_RE = re.compile(
    r"\b(?:account|search|support|analytics|export|marketing|data_flow|backup|"
    r"audit_record|tombstone|legal_hold|cache|email_delivery|object)_\d+\b"
)

# the prefix of a resource id says which service owns it
PREFIX_SYSTEM = {
    "account": "account_service",
    "search": "search_service",
    "support": "support_platform",
    "analytics": "analytics_platform",
    "export": "export_service",
    "marketing": "marketing_platform",
    "data_flow": "integration_service",
    "backup": "backup_service",
    "audit_record": "security_service",
    "tombstone": "identity_service",
    "legal_hold": "legal_service",
    "cache": "cache_service",
    "email_delivery": "email_delivery_service",
    "object": "object_storage",
}


def prefix_of(rid):
    m = re.match(r"([a-z_]+?)_\d+$", rid)
    return m.group(1) if m else ""


def system_of(rid):
    return PREFIX_SYSTEM.get(prefix_of(rid), "")


def norm_email(value):
    return value.strip().lower() if isinstance(value, str) else value


def norm_phone(value):
    if not isinstance(value, str):
        return None
    digits = re.sub(r"\D", "", value)
    return digits if len(digits) >= 7 else None


def iso_key(ts):
    """Timestamps in this dataset are all zulu ISO strings, so they sort as text."""
    return ts or ""


def null_like(value):
    return value is None or (isinstance(value, str) and value.strip().lower() in ("", "null", "none", "n/a"))
