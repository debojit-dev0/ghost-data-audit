"""Loads the whole dataset once and indexes it for the auditor."""

import csv
import re
from collections import defaultdict

from .model import EvidenceFile
from .readers.json_reader import read_json
from .readers.log_reader import read_log
from .readers.ocr_reader import load_cache, read_ocr, save_cache
from .readers.sql_reader import read_sql
from .readers.text_reader import read_text
from .util import DATASET_DIR, norm_email


def read_csv(name):
    with open(DATASET_DIR / name, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


LINK_EVENT = re.compile(r"linked (\S+) \((.+?)\) to (\S+@\S+) and (user_\d+)")
ATTACH_EVENT = re.compile(r"confirmed (\S+) \((.+?)\) belongs only to (\S+@\S+) and (user_\d+)")


class Registry:
    def __init__(self, refresh_ocr=False):
        self.files = {}
        self.facts = []
        self.coverages = []
        self.activity = read_csv("system_activity.csv")
        self.identity_links = []        # (rid, keys, activity_id, label, event_time)
        self._load_manifest()
        self._load_activity_links()
        self._load_evidence(refresh_ocr)
        self._index()

    # -- loading ---------------------------------------------------------
    def _load_manifest(self):
        for row in read_csv("evidence_files.csv"):
            self.files[row["file_id"]] = EvidenceFile(row["file_id"], row["file_path"], row["origin"], row["captured_at"])

    def _load_activity_links(self):
        for ev in self.activity:
            if ev["event_type"] != "LINK_RESOURCE_IDENTITY":
                continue
            m = LINK_EVENT.search(ev["details"]) or ATTACH_EVENT.search(ev["details"])
            if not m:
                continue
            rid, label, email, ref = m.groups()
            keys = frozenset([("email", norm_email(email.rstrip(".;"))), ("ref", ref)])
            self.identity_links.append((rid, keys, ev["activity_id"], label, ev["event_time"]))

    def _load_evidence(self, refresh_ocr):
        cache = {} if refresh_ocr else load_cache()
        before = len(cache)
        labels = [(l[0], l[3]) for l in self.identity_links]
        for file in self.files.values():
            path = (DATASET_DIR / file.path).resolve()
            if not path.is_relative_to((DATASET_DIR / "evidence").resolve()):
                print(f"  ! skipping {file.file_id}: path leaves dataset/evidence")
                continue
            suffix = path.suffix.lower()
            if suffix == ".sql":
                facts, covs = read_sql(file, path)
            elif suffix == ".json":
                facts, covs = read_json(file, path)
            elif suffix == ".log":
                facts, covs = read_log(file, path)
            elif suffix == ".txt":
                facts, covs = read_text(file, path)
            elif suffix in (".png", ".pdf"):
                facts, covs = read_ocr(file, path, cache, labels)
            else:
                continue
            self.facts.extend(facts)
            self.coverages.extend(covs)
        if len(cache) != before:
            save_cache(cache)

    def _index(self):
        self.by_rid = defaultdict(list)
        self.rids_for_key = defaultdict(set)
        for fact in self.facts:
            self.by_rid[fact.rid].append(fact)
            for key in fact.keys:
                self.rids_for_key[key].add(fact.rid)
        for rid, keys, *_rest in self.identity_links:
            for key in keys:
                self.rids_for_key[key].add(rid)
        self.links_of = defaultdict(set)
        for fact in self.facts:
            for other in fact.links:
                self.links_of[fact.rid].add(other)
                self.links_of[other].add(fact.rid)
        # resources that carry an identifier somewhere; anything else is "keyless"
        self.owned = {f.rid for f in self.facts if f.keys}
        self.owned |= {l[0] for l in self.identity_links}
        self.link_time = {l[0]: l[4] for l in self.identity_links}
        self.kind_of_rid = {}
        for fact in self.facts:
            self.kind_of_rid.setdefault(fact.rid, fact.kind)
