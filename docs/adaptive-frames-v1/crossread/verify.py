#!/usr/bin/env python3
"""Recheck every cross-read identity, answer, cardinality, mode and worker start."""
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path

root = Path(__file__).resolve().parent


def rows(file):
    with gzip.open(root / file, "rt") as stream:
        yield from map(json.loads, stream)


def check(result, note):
    if not result:
        raise ValueError(note)


builds = {(b["suite"], b["variant"] + ("-fast" if b["fast_v5"] else "")): b
          for b in rows("../gated-builds.jsonl.gz")}
check(len(builds) == 44 and all(b["status"] == "ok" for b in builds.values()), "missing store")
cases = {}
for row in rows("cases.jsonl.gz"):
    key = row["label"], row["index"]
    check(key not in cases and row["sha256"] == hashlib.sha256(row["query"].encode()).hexdigest(),
          "case identity")
    cases[key] = row
check(len(cases) == 264, "missing query")
pending = {(s, a, f, m, i, r) for s, a in builds for f in (0, 1) for m in ("http", "ids")
           for i in range(66) for r in (0, 1)}
modes, answers, identities = Counter(), Counter(), {}
for row in rows("queries.jsonl.gz"):
    s, a, m = row["label"], row["arm"], row["mode"]
    pending.remove((s, a, row["fast_v5"], m, row["index"], row["repeat"]))
    case, build = cases[s, row["index"]], builds[s, a]
    check(row["pos"] == build["files"]["pos"]["sha256"] and case["source"] == build["source_sha256"],
          "store drift")
    check(row["binary"] == identities.setdefault(m, row["binary"]), "changed worker")
    if m == "http":
        check(build["binary_sha256"] == row["binary"], "wrong CLI")
    check(row["status"] == "ok" and row["start"] == 1 and row["count"] == case["count"]
          and row["actual"] == case["expected"] and row.get("id_rows", row["count"]) == row["count"],
          "incorrect answer or restarted worker")
    modes[m] += 1
    answers[m] += row["count"]
check(not pending, "missing worker results")
print(json.dumps(dict(stores=len(builds), cases=len(cases), checks=modes, bindings=answers, binaries=identities),
                 indent=2))
