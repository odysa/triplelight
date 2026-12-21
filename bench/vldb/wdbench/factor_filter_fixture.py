"""Independent small integer postings for checking streaming physical traces."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from factor_compressed_trials import Request, attempt
from factor_compressed_receipts import confirmed, read
from factor_diagnostic import encoded, write
from factor_filter_projection import receipt
from factor_filter_trials import PRIMARY, READERS, configure
from factor_filter_verified import REVISION, route
from factor_meter import Meter
from factor_panel import build, release
from factor_race_report import probes
from factor_scope import digest, require

EARLIER = "09689f67fdbb7281f0d06e391067beb90e9215e9"
DOMAINS = {
    "all": range(8193), "even": range(0, 8193, 2), "odd": range(1, 8193, 2),
    "short": range(31), "minimum": range(32), "rare": range(0, 8192, 32),
    "near": range(512), "edge": range(8192), "last": range(7681, 8193),
    "reverse": range(0, 8192, 32), "upper": range(8193, 8225),
}
CASES = (
    ("all", "even"), ("all", "short"), ("all", "minimum"),
    ("all", "rare"), ("rare", "all"), ("near", "edge"),
    ("near", "all"), ("all", "upper"), ("reverse", "all"),
    ("rare", "all", "odd"), ("reverse", "all", "even"),
    ("last", "upper", "all"), ("near", "edge", "even"),
)


def triple(key, name):
    return f"<urn:source> <urn:{name}> {key}" if name == "reverse" else f"{key} <urn:{name}> <urn:tag>"


def records():
    for name, domain in DOMAINS.items():
        for i in domain:
            yield (triple(f"<urn:k{i}>", name) + " .\n").encode()
    for i in DOMAINS["all"]:
        for j in range(i % 4):
            yield f"<urn:k{i}> <urn:w> <urn:l{j}> .\n".encode()


def fixture(members):
    live = set.intersection(*(set(DOMAINS[k]) for k in members))
    expected = sum(max(1, i % 4) ** 2 for i in live)
    fixed = " . ".join(triple("?x", k) for k in members)
    query = ("SELECT (COUNT(*) AS ?n) WHERE { " + fixed + " OPTIONAL { ?x <urn:w> ?u }"
             " OPTIONAL { ?x <urn:w> ?v } }")
    return Request(query.encode(), "generated", expected, len(members)), len(live)


def collect(folder, loader, worker, controls, revision):
    folder.mkdir(mode=0o700)
    stamp = release(worker, "wdbench-ids", revision)
    meter = Meter()
    outcomes = Counter()
    with build(loader, b"".join(records())) as (graph, source), ThreadPoolExecutor(max_workers=1) as pool:
        for i, item in enumerate(CASES):
            job, _ = fixture(item)
            for arm in controls:
                name = folder / f"{i}-{arm}"
                packet = attempt(worker / "wdbench-ids", graph, name, arm, job, meter, pool,
                                 count=source["triples"], configure_worker=configure)
                write(name.with_suffix(".json"), packet)
                outcomes[packet["reply"]["status"]] += 1
    require(release(worker, "wdbench-ids", revision) == stamp)
    write(folder / "complete.json", dict(worker=stamp, graph=source["graph"], outcomes=outcomes))


def evaluate(folder, controls, revision):
    completion = read(folder / "complete.json")
    require(completion["worker"]["revision"] == revision)
    require(completion["graph"] == digest(b"".join(records())))
    checks, totals, outcomes, ledger = [], {k: Counter() for k in controls}, Counter(), []
    for i, members in enumerate(CASES):
        job, live = fixture(members)
        answers = {}
        for mode in controls:
            name = folder / f"{i}-{mode}"
            packet = read(name.with_suffix(".json"))
            row = receipt(name, packet, mode, job)
            outcomes[packet["reply"]["status"]] += 1
            retained = {key: val for key, val in row.items() if key != "process"}
            ledger.append(retained)
            summary = dict(status=row["status"], reader=route(row))
            totals[mode][row["status"]] += 1
            totals[mode]["reader_" + summary["reader"]] += 1
            if confirmed(row):
                require(row["number"] == job.expected and row["logical"]["live"] == live)
                physical = row["physical"]
                count = probes(row["logical"])
                summary.update(probes=count, work=digest(encoded(retained)))
                totals[mode]["probes"] += count
                totals[mode].update(physical)
            answers[mode] = summary
        checks.append(dict(query=digest(job.query), inputs=[len(DOMAINS[k]) for k in members],
                           live=live, count=job.expected, attempts=answers))
    require(outcomes == completion["outcomes"])
    return dict(**completion, ledger=digest(encoded(ledger)), totals=totals, checks=checks)


def compare(before, after):
    audit = Counter()
    for a, b in zip(before["checks"], after["checks"], strict=True):
        require(a["query"] == b["query"])
        for name in PRIMARY:
            old, new = a["attempts"][name], b["attempts"][name]
            audit["identical" if old == new else "changed"] += 1
    return dict(earlier=before, matched=after, repeated=audit)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("loader", "previous", "matched", "private", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    previous, current = args.private / "previous", args.private / "matched"
    if not args.replay:
        args.private.mkdir(mode=0o700)
        collect(previous, args.loader, args.previous, PRIMARY, EARLIER)
        collect(current, args.loader, args.matched, READERS, REVISION)
    result = compare(evaluate(previous, PRIMARY, EARLIER), evaluate(current, READERS, REVISION))
    write(args.output, result)
