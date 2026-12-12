"""Plain-text handover notes: '- time | system | resource | TYPE | RESULT | subject'."""

from .ledger import ledger_fact


def read_text(file, abs_path):
    facts = []
    for line in abs_path.read_text(encoding="utf-8").splitlines():
        line = line.strip().lstrip("-").strip()
        parts = [p.strip() for p in line.split("|")]
        if len(parts) != 6 or not parts[0].startswith("20"):
            continue
        when, _system, rid, rtype, result, subject = parts
        fact = ledger_fact(file, when, rid, rtype, result, subject)
        if fact:
            facts.append(fact)
    return facts, []
