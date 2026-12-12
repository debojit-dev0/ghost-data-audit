"""Who is the data subject? Current and historical identifiers per user_id."""

from collections import defaultdict
from dataclasses import dataclass, field

from .registry import read_csv
from .util import norm_email, norm_phone


@dataclass
class Subject:
    user_id: str
    name: str = ""
    emails: set = field(default_factory=set)
    phones: set = field(default_factory=set)
    hashes: set = field(default_factory=set)

    def keys(self):
        out = {("ref", self.user_id)}
        out |= {("email", e) for e in self.emails}
        out |= {("phone", p) for p in self.phones}
        out |= {("hash", h) for h in self.hashes}
        return out


class IdentityBook:
    def __init__(self):
        self.subjects = {}
        self._current = {}
        self._historic = defaultdict(list)
        for row in read_csv("user_identities.csv"):
            s = Subject(row["user_id"], row["name"])
            s.emails.add(norm_email(row["email"]))
            if norm_phone(row["phone"]):
                s.phones.add(norm_phone(row["phone"]))
            if row["email_hash"]:
                s.hashes.add(row["email_hash"].lower())
            self.subjects[s.user_id] = s
            self._current[norm_email(row["email"])] = s.user_id
        self.audit_ids = defaultdict(list)       # user_id -> audit rows
        for row in read_csv("user_audit_log.csv"):
            s = self.subjects.get(row["user_id"])
            if s is None:
                continue
            self.audit_ids[s.user_id].append(row)
            for value in (row["old_value"], row["new_value"]):
                if row["field_name"] == "email":
                    s.emails.add(norm_email(value))
                    self._historic[norm_email(row["old_value"])].append((row["event_time"], s.user_id))
                elif row["field_name"] == "email_hash":
                    s.hashes.add(value.lower())
                elif row["field_name"] == "phone" and norm_phone(value):
                    s.phones.add(norm_phone(value))

    def resolve(self, email):
        """Subject for a request email (current or old address), or None."""
        e = norm_email(email)
        if e in self._current:
            return self.subjects[self._current[e]]
        if e in self._historic:
            # an address that was later reassigned: the latest owner of it wins
            return self.subjects[sorted(self._historic[e])[-1][1]]
        return None
