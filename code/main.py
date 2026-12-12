#!/usr/bin/env python3
"""Ghost Data Still Exists - deletion audit agent.

Usage:
    python3 code/main.py                       # audits dataset/deletion_requests.csv -> output.csv
    python3 code/main.py --samples             # audits the 32 public samples -> stdout summary
    python3 code/main.py --input X --output Y  # custom paths
"""

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ghostaudit.auditor import Auditor            # noqa: E402
from ghostaudit.steps import build_steps          # noqa: E402
from ghostaudit.util import DATASET_DIR, REPO_ROOT  # noqa: E402


def case_sort_key(case_id):
    head, _, tail = case_id.rpartition("_")
    return (head, int(tail)) if tail.isdigit() else (case_id, 0)


def run(input_path, output_path, auditor=None):
    auditor = auditor or Auditor()
    with open(input_path, newline="", encoding="utf-8") as fh:
        cases = list(csv.DictReader(fh))
    rows = []
    for case in sorted(cases, key=lambda c: case_sort_key(c["case_id"])):
        result = auditor.audit(case)
        rows.append((case["case_id"], result.status, build_steps(result)))
    with open(output_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(["case_id", "deletion_status", "steps_json"])
        for case_id, status, steps in rows:
            writer.writerow([case_id, status, json.dumps(steps, separators=(",", ":"), sort_keys=True, ensure_ascii=False)])
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", default=str(DATASET_DIR / "deletion_requests.csv"))
    ap.add_argument("--output", default=str(REPO_ROOT / "output.csv"))
    ap.add_argument("--samples", action="store_true", help="run the public sample requests instead")
    ap.add_argument("--refresh-ocr", action="store_true", help="re-run OCR instead of using code/cache")
    ap.add_argument("--use-llm", action="store_true",
                    help="ask a model about request texts the rules cannot place (needs ANTHROPIC_API_KEY)")
    args = ap.parse_args()

    if args.samples:
        args.input = str(DATASET_DIR / "sample_deletion_requests.csv")
        args.output = str(REPO_ROOT / "code" / "evaluation" / "sample_predictions.csv")

    from ghostaudit.registry import Registry
    fallback = None
    if args.use_llm:
        from ghostaudit import llm_intent
        fallback = llm_intent.make_fallback()
    auditor = Auditor(Registry(refresh_ocr=args.refresh_ocr), intent_fallback=fallback)
    rows = run(args.input, args.output, auditor)
    by_status = {}
    for _cid, status, _steps in rows:
        by_status[status] = by_status.get(status, 0) + 1
    print(f"wrote {len(rows)} rows to {args.output}  {by_status}")
    if not args.samples:
        from ghostaudit.usage import write_usage_report
        write_usage_report(REPO_ROOT / "code" / "evaluation" / "usage_report.md", len(rows), args.use_llm)


if __name__ == "__main__":
    main()
