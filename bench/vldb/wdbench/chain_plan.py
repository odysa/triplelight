"""Pin the syntax census and select previously small paired memory refusals."""

import argparse
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path

from component_plan import ALARM, BYTES, CAP, FULL, MODES, ROOT, STARTUP, STORE, TRIPLES, print_json, require, stamp
from prepare import REVISION, cases, digest

RESULTS = ROOT / "runtime-accounting/chain"
ARMS = ("off", "replay", "weighted", "masked")
QUOTAS = (32, 1024)
PIN = "92f8925a3ed99f3adc5a21e80f84967335c6f5336c498478c123982242ecc12e"
ELIGIBLE = "84b08b547b4510f1ebe2a755f476793d2076f80eee080997fac02f167d0fe09f"
WORK = 1 << 26
SPACE = (15 << 30) + (64 << 20)
CHECK_INTERVAL = 0.25


@dataclass(frozen=True)
class Job:
    text: bytes
    variables: set
    rows: int
    accepted: bool

    @property
    def cohort(self):
        return "connected" if self.accepted else "control"


def synthetic():
    triples = [("a", "p", "b"), ("b", "p", "a"), ("a", "q", "d"), ("b", "q", "e"), ("c", "q", "e")]
    db = "".join(f"<urn:{a}> <urn:{p}> <urn:{b}> .\n" for a, p, b in triples).encode()
    prefix = b"PREFIX : <urn:> SELECT "
    jobs = [
        Job(prefix + b"?x { ?x :p*/:p*/:p* :a }", {"x"}, 8, True),
        Job(prefix + b"?y ?x { ?x :q ?y . :a :p/(:p*|:p*) ?x }", {"x", "y"}, 4, True),
        Job(prefix + b"?x ?y { ?x :p/:p* :a . ?y :q/:q* :e }", {"x", "y"}, 4, False),
    ]
    return db, jobs


def schedule():
    """One worker per quota and interface. Rotate policies within a worker."""
    for q, cap in enumerate(QUOTAS):
        for m in range(2):
            delivery = MODES[(q + m) % 2]
            for i in range(3):
                for j in range(len(ARMS)):
                    offset = (i + m + j) % len(ARMS)
                    arm = ARMS[offset] if not q else ARMS[-1 - offset]
                    yield cap, delivery, i, arm


def cohort(source, keys):
    from docs.vldb import rescore
    from docs.vldb.cardinality import report, volume_checked

    corpus = cases(source, "full")
    index = {c.key: c for c in corpus}
    hashes = sorted(digest(c.query) for c in corpus)
    require(len(index) == len(corpus) == 2658 and stamp(hashes) == FULL, "changed corpus")
    selected = json.loads(keys.read_bytes())
    require(stamp(selected) == ELIGIBLE and len(set(selected)) == 37, "changed syntactic admissions")
    eligible = {k for k, c in index.items() if digest(c.query) in selected}
    require(len(eligible) == 37, "duplicated or unknown SELECT")
    meetings = {k: v for k, v in rescore.logs() if k.endswith("-meeting")}
    require(list(meetings) == ["full-crj1-ids-meeting", "full-crj1-http-meeting"], "changed pressure base")
    archived = report.anchors()[0]
    lengths = volume_checked.counts(include_repeat=True, include_secondary=True)
    paired = {k for k in index if all(m[k] == "memory_limit" for m in meetings.values())}
    small = {k for k in paired if k not in archived and 0 < lengths.get(k, 0) <= 2048}
    require(len(paired) == 752 and len(small) == 3 and len(small & eligible) == 2, "changed trial set")

    def prior(k):
        return "/".join(m[k] if isinstance(m[k], str) else "ok" for m in meetings.values())

    def size(k):
        if k in archived:
            return "earlier_typed"
        if k not in lengths:
            return "unknown"
        return "over" if lengths[k] > CAP else "within_rows"

    jobs = [Job(index[k].query, index[k].variables, lengths[k], k in eligible)
            for k in sorted(small, key=lambda k: (k not in eligible, digest(index[k].query)))]
    counts = Counter(index[k].category for k in eligible)
    require(counts == {"paths": 4, "c2rpqs": 33}, "changed syntactic admissions")
    info = dict(groups=counts, eligible=ELIGIBLE, total=len(corpus), prior=Counter(map(prior, eligible)),
                sizes=Counter(map(size, eligible)), paired=Counter(map(size, eligible & paired)),
                receipt=volume_checked.RECEIPT, admitted=len(eligible), prior_refusals=len(paired))
    return jobs, info


def registration(jobs, info):
    db, fixtures = synthetic()
    steps = list(schedule())
    require(len(steps) == len(set(steps)) == 48, "incomplete sequence")

    def manifest(data):
        require([j.accepted for j in data] == [True, True, False], "changed eligibility")
        return stamp([(digest(j.text), sorted(j.variables), j.rows, j.cohort) for j in data])

    return dict(format="anchored-chain-v1", store=STORE, triples=TRIPLES, corpus=FULL, revision=REVISION,
                syntax=info, real=manifest(jobs), fixture=manifest(fixtures), graph=digest(db),
                arms=list(ARMS), quotas_mib=list(QUOTAS), deliveries=list(MODES),
                attempts=len(steps), schedule=stamp(steps), stop_after_work=WORK, max_rows=CAP, max_bytes=BYTES,
                timeout_seconds=8, supervisor=ALARM, startup=STARTUP, cache_mib=1024,
                free_bytes=SPACE, guard_seconds=CHECK_INTERVAL, spill=False)


def open_panel(source, keys):
    raw = (RESULTS / "plan.json").read_bytes()
    require(digest(raw) == PIN, "changed registration bytes")
    plan = json.loads(raw)
    if source is None:
        db, jobs = synthetic()
        info = plan["syntax"]
        expected = registration(jobs, info)
        expected["real"] = plan["real"]
    else:
        db = None
        jobs, info = cohort(source, keys)
        expected = registration(jobs, info)
    require(plan == expected, "changed registered panel")
    return plan, jobs, db


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("keys", type=Path)
    opts = cli.parse_args()
    print_json(registration(*cohort(opts.source, opts.keys)))
