"""Data classes passed between readers, registry and auditor."""

from dataclasses import dataclass
from typing import FrozenSet

# observed states of a resource
PRESENT = "PRESENT"          # record exists (should be deleted)
ABSENT = "ABSENT"            # confirmed not there
EXPOSED = "EXPOSED"          # record exists and shows prohibited identifiers
REDACTED = "REDACTED"
ANONYMIZED = "ANONYMIZED"
ACTIVE = "ACTIVE"            # a data flow / restore path that is live
DISABLED = "DISABLED"
BLOCKED = "BLOCKED"
RETAINED = "RETAINED"        # policy-required record that still exists


@dataclass(frozen=True)
class EvidenceFile:
    file_id: str
    path: str
    origin: str
    captured_at: str


@dataclass
class Fact:
    """One observation of one resource taken from one evidence file."""

    file_id: str
    when: str                      # observation time (record time, else capture time)
    captured_at: str               # manifest capture time of the file
    rid: str
    kind: str                      # semantic record kind, see policy.KIND_*
    state: str
    keys: FrozenSet[tuple] = frozenset()   # ("email", x) ("ref", x) ("hash", x) ("phone", x)
    links: FrozenSet[str] = frozenset()    # other resource ids named in the record
    listing: bool = False          # True for omission-based absence facts
    origin: str = ""


@dataclass
class Coverage:
    """A file that lists a whole system, so that a missing row means 'gone'."""

    file_id: str
    captured_at: str
    systems: FrozenSet[str]
    present_rids: FrozenSet[str] = frozenset()
