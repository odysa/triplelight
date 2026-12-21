"""Freeze, collect or replay every WDBench unary-root OPTIONAL scalar under nine controls."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from statistics import median_low

from audit_pack import STORE, sha
from factor_compressed_cases import ARMS, POLICIES
from factor_compressed_receipts import confirmed, cross_order, cross_source, read, replay
from factor_compressed_trials import MODES, REVISION, TIERS, capture, order, register, requests
from factor_diagnostic import encoded, write
from factor_follow_verified import versus
from factor_race_report import probes
from factor_scope import digest, require
from factor_verified import pressure
from run import TRIPLES

DIRECT = MODES[0]


def distribution(values):
    values = list(values)
    if not values:
        return dict(n=0)
    return dict(n=len(values), median=median_low(values), maximum=max(values))


def totals(rows, key, skip=()):
    combined = Counter()
    for row in rows:
        combined.update({k: n for k, n in (row.get(key) or {}).items() if k not in skip})
    return combined


def panel(rows):
    memory = [r["memory"] for r in rows if r.get("memory")]
    process = [r["process"] for r in rows if r.get("process")]
    reports = [r["physical"] for r in rows if "physical" in r]
    fields = ("rss", "footprint", "before_rss", "before_footprint", "growth_rss", "growth_footprint")
    return dict(attempts=len(rows), outcomes=Counter(r["status"] for r in rows),
                shutdown=Counter(r.get("shutdown", "unstarted") for r in rows),
                selections=Counter(r.get("selection", "unstarted") for r in rows),
                reasons=Counter(r["decision"] for r in rows if "decision" in r),
                provisional=totals(rows, "provisional"),
                projection=totals(rows, "physical", ("largest_request", "pool_bytes")),
                largest_request=max((d.get("largest_request", 0) for d in reports), default=None),
                largest_pool=max((d.get("pool_bytes", 0) for d in reports), default=None),
                plans=sum("logical" in r for r in rows), logical=totals(rows, "logical"),
                budget=totals(rows, "memory", ("request", "v", "saturated", "force_rows", "limit_bytes")),
                peak=distribution(m["peak_reserved_bytes"] for m in memory),
                samples=sum(m["readings"] for m in process), lost_samples=sum(m["unavailable"] for m in process),
                process={k: distribution(m[k] for m in process if k in m) for k in fields})


def contract(matrix):
    available = [r["number"] for r in matrix.values() if "number" in r]
    if len(set(available)) > 1:
        return "disagreement"
    if matrix and len(available) == len(matrix):
        return "unanimous"
    return "partial_agreement" if len(available) > 1 else "insufficient"


def pairs(jobs, lookup, mode, target, comparator=None):
    result = Counter()
    signs = Counter()
    for job in jobs:
        a, b = lookup[job, mode], lookup[job, target]
        signs[f"{a['status']} to {b['status']}"] += 1
        if not (confirmed(a) and confirmed(b)) or a["number"] != b["number"]:
            result["incomplete"] += 1
            continue
        if comparator:
            result[comparator(a, b) or "checked"] += 1
        for name, value in (("probes", lambda r: probes(r["logical"])),
                            ("reserved", lambda r: r["memory"]["peak_reserved_bytes"]),
                            ("rss", lambda r: r["process"].get("rss")),
                            ("growth", lambda r: r["process"].get("growth_rss"))):
            x, y = value(a), value(b)
            if x is None or y is None:
                result[f"{name}_missing"] += 1
                continue
            result[f"{name}_{versus(y, x)}"] += 1
            if name == "probes":
                result["control_probes"] += x
                result["candidate_probes"] += y
    require(sum(signs.values()) == len(jobs))
    return dict(transitions=signs, comparison=result)


def group(jobs, lookup):
    agreement = Counter(contract({m: lookup[j, m] for m in MODES}) for j in jobs)
    sources = {arm: pairs(jobs, lookup, arm.split("/")[0] + "/scalar", arm, cross_source)
               for arm in ARMS if not arm.endswith("/scalar")}
    schedules = {policy: pairs(jobs, lookup, f"joined/{policy}", f"follow/{policy}", cross_order)
                 for policy in POLICIES}
    return dict(assigned=len(jobs), agreement=agreement, sources=sources, schedules=schedules,
                versus_direct={arm: pairs(jobs, lookup, DIRECT, arm) for arm in ARMS},
                modes={mode: panel([lookup[j, mode] for j in jobs]) for mode in MODES})


def reduce(folder, jobs, frozen):
    require(read(folder / "schedule.json") == frozen)
    meta = read(folder / "complete.json")
    require(meta["source"] == dict(triples=TRIPLES, manifest=STORE))
    require(meta["worker"]["revision"] == REVISION and sha(meta["worker"]["sha256"]))
    lookup, ledger = {}, []
    for i, (_, mode, job) in enumerate(order(jobs)):
        packet = read(folder / f"{i:03}.json")
        row = replay(folder / f"{i:03}", packet, mode, job)
        require((job, mode) not in lookup)
        ledger.append(row)
        lookup[job, mode] = row
    require(len(lookup) == frozen["attempts"])
    groups = {t: group([j for j in jobs if j.tier == t], lookup) for t in TIERS}
    source = [(str(p.relative_to(folder)), digest(p.read_bytes()))
              for p in sorted(folder.rglob("*")) if p.is_file()]
    return dict(frozen=frozen, worker=meta["worker"], archive=digest(encoded(source)),
                receipts=digest(encoded(ledger)), groups=groups, all=group(jobs, lookup))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("register", "capture", "reduce"))
    for name in ("queries", "receipts", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--private", type=Path)
    parser.add_argument("--worker", type=Path)
    parser.add_argument("--store", type=Path)
    parser.add_argument("--stop", help="end of the allocated read-only window in UTC, YYYY-MM-DDTHH:MM:SS")
    args = parser.parse_args()
    assigned = list(requests(args.queries, args.receipts))
    frozen = register(assigned)
    if args.mode == "register":
        write(args.output, frozen)
    elif args.mode == "reduce":
        write(args.output, reduce(args.private, assigned, frozen))
    else:
        stop = datetime.fromisoformat(args.stop).replace(tzinfo=timezone.utc).timestamp()
        require(args.output.read_bytes() == encoded(frozen))
        require(pressure(args.private.parent, stop) is None)
        capture(args.private, assigned, frozen, args.store, args.worker, stop)
