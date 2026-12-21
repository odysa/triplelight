"""Find separate typed recoveries for all small ordinary references refused by each historical job."""

import argparse
from collections import Counter
from pathlib import Path
import subprocess
import sys

from .. import rescore, rescore_full
from . import archived, costs, reference, report
from audit_pack import STORE, ordered, parse, require
import corpus
import corpus_extended as extension
import corpus_pack
import corpus_v3_pack as bridge
from factor_diagnostic import write
from prepare import digest


SUMMARIES = {"extensions": "ed28c5d839de0f16b9eb11f3cd8126e6cba7167306fdb05d74b4e10d67d49b71",
             "v3": "e82ffc14fc7b45d673efbb81e6a9e0fd9818e7eb7ce72e3fb479e1c770005c2f"}
DISJOINT = "a7e3684626595afec0c2f5db8d94ec6f427f51a75b9dee0f439c1c45f5a3c62b"


def small_failures(bags):
    groups = [{key for key, state in attempts.items()
               if state == "memory_limit" and key in bags and bags[key][1][0] <= costs.ROWS}
              for _, attempts in rescore.logs()]
    require(len(groups) == 4 and all(group == groups[0] for group in groups), "inconsistent eligible cases")
    return groups[0]


def disjoint(bags):
    path = rescore.RESULTS / "crj-reference/disjoint-workers.json"
    raw = path.read_bytes()
    require(digest(raw) == DISJOINT, "unexpected disjoint-worker evidence")
    verifier = rescore.BENCH / "vldb/crj/reference/disjoint_workers.py"
    subprocess.run([sys.executable, "-B", verifier, path, "--verify"], timeout=60, check=True, capture_output=True)
    data = parse(raw)
    key = data["key"]
    require(data["expected"] == bags[key][1] and data["settings"]["memory_mb"] == 1024
            and data["manifest_sha256"] == STORE, "different disjoint trial or reference")
    trials = {}
    for row in data["attempts"]:
        arm = row["mode"] + ("_enabled" if row["enabled"] else "_disabled")
        trials.setdefault(row["arm"], {})[arm] = row["response"]["status"]
    return key, dict(sha256=DISJOINT, attempts=len(data["attempts"]), case=key, trials=trials)


def group_status(rows, bags, targets):
    statuses, selected = Counter(), {}
    recovered = set()
    for row in rows:
        key, status = row["id"], row["status"]
        statuses[status] += 1
        if status == "ok":
            require(row["typed"] == bags[key][1], "later control bag mismatch")
        if key in targets:
            selected.setdefault(key, Counter())[status] += 1
            if status == "ok":
                recovered.add(key)
    require(sum(statuses.values()) == len(rows), "schedule partition")
    return recovered, dict(statuses=statuses, selected=selected)


def campaign(observer, folder, tag, validator, bags, targets):
    root = archived.PACKS / folder
    summary = corpus_pack.pinned(root / "summary.json", SUMMARIES[folder])
    run, identity = extension.read_run(root / f"{tag}.json.gz", tag)
    require(summary["packs_sha256"][tag] == identity, "different timing schedule")
    meta, groups, _ = validator(run, tag, observer)
    require(meta["store"] == STORE and meta["memory_mib"] == 1024, "changed graph or memory budget")
    terms = [meta[k] for k in ("max_rows", "max_bytes", "timeout_s")]
    regular = terms == [costs.ROWS, costs.JSON, 60]
    require(regular or terms == [1_000_000, 512 << 20, 180], "unknown delivery protocol")
    hits, arms = set(), {}
    for arm, rows in groups.items():
        found, arms[arm] = group_status(rows, bags, targets)
        hits.update(found)
    return hits, regular, dict(sha256=identity, limits=terms, workers=meta["binaries"],
                               assigned=sum(len(g) for g in groups.values()), arms=arms)


def replay():
    cases = ordered("full")
    bags, batches, lower, _ = reference.base(cases)
    proofs, _ = reference.reconcile([c.key for c in cases], batches, lower)
    eligible = small_failures(bags)
    key, empty = disjoint(bags)
    standard = {key}
    wide = {key}
    unary = report.controls(proofs, bags)
    path = rescore_full.WEIGHTED
    if unary["contrasts"][f"{path}/standard/both"]["status"]["ok"]:
        standard.add(path)
    observer = extension.read_run(archived.PACKS / f"{corpus.OBSERVER}.json.gz", corpus.OBSERVER)[0]
    corpus_pack.validate(observer, corpus.OBSERVER)
    schedules = {}
    for mode in ("ids", "http"):
        for folder, phase, validator in [("extensions", "timing-crj6-crj9", extension.panel.validate),
                                         ("v3", "bridgeTime-crj467-domain3", bridge.validate)]:
            tag = f"{phase}-{mode}"
            found, regular, schedules[tag] = campaign(observer, folder, tag, validator, bags, eligible)
            (standard if regular else wide).update(found)
    require(standard | wide <= eligible, "not a matched target")
    return dict(format="wd-recovery-witnesses-v1", eligible=len(eligible), standard=len(standard),
                wider_only=len(wide - standard), unresolved=len(eligible - standard - wide),
                standard_rows=sum(bags[k][1][0] for k in standard),
                wider_only_rows=sum(bags[k][1][0] for k in wide - standard),
                disjoint=empty, unary=unary, schedules=schedules)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    write(parser.parse_args().output, replay())
