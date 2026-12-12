#!/usr/bin/env python3
"""Score predictions against a reference output.csv.

    python3 code/evaluation/main.py                       # samples: run the agent, then score
    python3 code/evaluation/main.py --pred X --ref Y -v   # score existing files, print every miss

Metrics
    status       deletion_status equal
    row          status and the whole steps array equal
    step         steps matched by (phase, system, resource, operation, state, evidence) over
                 max(len(pred), len(ref)); order is ignored here
    field        field-by-field accuracy over steps aligned by step_no
    sequence     the ordered list of (operation, resource) identical
"""

import argparse
import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from ghostaudit.util import DATASET_DIR  # noqa: E402

FIELDS = ["phase", "system_id", "resource_id", "operation", "state", "evidence_id"]


def load(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return {r["case_id"]: (r["deletion_status"], json.loads(r["steps_json"])) for r in csv.DictReader(fh)}


def tup(step):
    return tuple(step[f] for f in FIELDS)


def score(pred, ref, verbose=False):
    n = len(ref)
    status_ok = row_ok = seq_ok = 0
    step_hits = step_total = 0
    field_hits = field_total = 0
    misses = []
    for cid, (rstatus, rsteps) in sorted(ref.items()):
        pstatus, psteps = pred.get(cid, ("MISSING", []))
        status_ok += pstatus == rstatus
        exact = pstatus == rstatus and psteps == rsteps
        row_ok += exact
        seq_ok += [(s["operation"], s["resource_id"]) for s in psteps] == [(s["operation"], s["resource_id"]) for s in rsteps]
        pset, rset = [tup(s) for s in psteps], [tup(s) for s in rsteps]
        remaining = list(rset)
        hit = 0
        for t in pset:
            if t in remaining:
                remaining.remove(t)
                hit += 1
        step_hits += hit
        step_total += max(len(pset), len(rset)) if (pset or rset) else 0
        for i in range(max(len(psteps), len(rsteps))):
            for f in FIELDS + ["step_no"]:
                field_total += 1
                if i < len(psteps) and i < len(rsteps) and psteps[i].get(f) == rsteps[i].get(f):
                    field_hits += 1
        if not exact:
            misses.append((cid, pstatus, rstatus, psteps, rsteps))
        if step_total == 0 and not psteps and not rsteps:
            pass
    pct = lambda a, b: f"{100 * a / b:.1f}%" if b else "n/a"
    summary = {
        "cases": n,
        "status_accuracy": pct(status_ok, n),
        "row_exact_match": pct(row_ok, n),
        "step_accuracy": pct(step_hits, step_total),
        "field_accuracy": pct(field_hits, field_total),
        "sequence_accuracy": pct(seq_ok, n),
        "counts": {"status_ok": status_ok, "row_ok": row_ok, "step_hits": step_hits, "step_total": step_total,
                   "field_hits": field_hits, "field_total": field_total, "seq_ok": seq_ok},
    }
    if verbose:
        for cid, ps, rs, psteps, rsteps in misses:
            print(f"--- {cid}: pred={ps} ref={rs}")
            pset, rset = {tup(s) for s in psteps}, {tup(s) for s in rsteps}
            for t in sorted(rset - pset):
                print("   missing :", t)
            for t in sorted(pset - rset):
                print("   extra   :", t)
            if pset == rset and psteps != rsteps:
                print("   (same steps, different order / numbering)")
    return summary


def run_custom():
    from ghostaudit.auditor import Auditor
    from ghostaudit.steps import build_steps
    import custom_cases

    auditor = Auditor(cases=custom_cases_for_planning(custom_cases))
    passed = 0
    for title, case, check in custom_cases.build():
        result = auditor.audit(case)
        steps = build_steps(result)
        ok, note = check(result.status, steps)
        passed += ok
        print(f"[{'PASS' if ok else 'FAIL'}] {case['case_id']} {title}: {result.status}, {len(steps)} steps ({note})")
        if not ok:
            for s in steps:
                print("      ", s["step_no"], s["phase"][:4], s["resource_id"], s["operation"], s["evidence_id"])
    print(f"{passed}/{len(custom_cases.build())} custom cases passed")


def custom_cases_for_planning(module):
    from ghostaudit.registry import read_csv
    built = [c for _t, c, _f in module.build()]
    replaced = {c["_base"] for c in built if "_base" in c}     # a variant stands in for the sample it came from
    real = [c for c in read_csv("sample_deletion_requests.csv") + read_csv("deletion_requests.csv")
            if c["case_id"] not in replaced]
    return real + built


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pred")
    ap.add_argument("--ref", default=str(DATASET_DIR / "sample_output.csv"))
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--custom", action="store_true", help="run the extra cases from custom_cases.py")
    args = ap.parse_args()

    if args.custom:
        run_custom()
        return

    if not args.pred:
        from main import run  # noqa: WPS433 (code/main.py)
        args.pred = str(HERE / "sample_predictions.csv")
        run(str(DATASET_DIR / "sample_deletion_requests.csv"), args.pred)
    result = score(load(args.pred), load(args.ref), args.verbose)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parents[0]))
    main()
