"""Check frozen schedules and compare matched OPTIONAL chain probes on every assignment."""

import argparse
from collections import Counter
from pathlib import Path

from . import chain_receipts, charge, experiment
from audit_pack import sha
from factor_compressed_receipts import read
from factor_compressed_trials import order
from factor_compressed_verified import panel
from factor_diagnostic import encoded, write
from factor_scope import digest, require

MODES = (*experiment.PRIMARY, "off", "packed")


def restore(folder, jobs, plan, evidence):
    """Verify worker, store, blocked stage and per-attempt identity before computing any pair."""
    require((folder / "schedule.json").read_bytes() == encoded(plan))
    manifest = read(folder / "complete.json")
    require(set(manifest) == {"worker", "phases"})
    worker = manifest["worker"]
    require(set(worker) == {"revision", "sha256"})
    require(worker["revision"] == plan["worker"] and sha(worker["sha256"]))
    require(set(manifest["phases"]) == set(experiment.STAGES))
    store = dict(triples=plan["triples"], manifest=plan["store"])
    stopped = None
    lookup = {}
    for name, modes in experiment.STAGES.items():
        stage = experiment.stage(plan, name)
        record = manifest["phases"][name]
        group = folder / name
        assigned = stage["attempts"]
        require(record["assigned"] == assigned == len(jobs) * len(modes))
        if record["blocked"]:
            require(set(record) == {"blocked", "assigned"})
            reason = record["blocked"]
            if stopped is None:
                require(reason in chain_receipts.DISK_STOPS)
                stopped = reason
            require(not group.exists() and reason == stopped)
            for job in jobs:
                for mode in modes:
                    lookup[job, mode] = dict(status="blocked_" + reason, tier=evidence[job.key].tier,
                                             answer="unavailable")
            continue
        require(set(record) == {"blocked", "assigned", "statuses"} and record["blocked"] is None)
        require(stopped is None)
        require((group / "schedule.json").read_bytes() == encoded(stage))
        require(read(group / "complete.json") == dict(source=store, worker=worker))
        statuses = Counter()
        for i, (_, mode, job) in enumerate(order(jobs, modes)):
            receipt = read(group / f"{i:03}.json")
            row = chain_receipts.replay(group / f"{i:03}", receipt, mode, job, evidence[job.key])
            status = row["status"]
            require((job, mode) not in lookup and (not stopped or status == stopped))
            lookup[job, mode] = row
            statuses[status] += 1
            if status in chain_receipts.DISK_STOPS:
                stopped = status
        require(encoded(statuses) == encoded(record["statuses"]))
        if stopped:
            stopped = "incomplete"
    require(len(lookup) == len(jobs) * len(MODES))
    return manifest, lookup


def matched(rows):
    """Status of scalar agreement. Only an independent size can earn the exact label."""
    values = [r["number"] for r in rows if r.get("number") is not None]
    if len(set(values)) > 1:
        return "disagreement"
    if any(r["answer"] in {"contradiction", "wrong_scalar"} for r in rows):
        return "invalid_answer"
    if len(values) < len(rows):
        return "incomplete"
    return "exact" if all(r["answer"] == "exact" for r in rows) else "native_agreement"


def breakdown(rows):
    totals = panel(rows)
    for field in ("answer", "support", "range"):
        totals[field] = Counter(r[field] for r in rows if field in r)
    totals["by_tier"] = Counter(f"{r['tier']} {r['answer']}" for r in rows)
    totals["active_exact"] = sum(r["answer"] == "exact" and r.get("selection") == "accepted" for r in rows)
    return totals


def comparison(a, b):
    return "less" if b < a else "more" if b > a else "equal"


def pairs(jobs, lookup, left, right):
    outcomes, agreement, ledger, physical = Counter(), Counter(), Counter(), Counter()
    for job in jobs:
        x, y = lookup[job, left], lookup[job, right]
        outcomes[f"{x['status']} to {y['status']}"] += 1
        verdict = matched([x, y])
        agreement[verdict] += 1
        if verdict not in ("exact", "native_agreement"):
            continue
        a, b = x["memory"], y["memory"]
        for key in ("peak_reserved_bytes", "flat_rows", "materialized_rows", "spill_bytes"):
            ledger[f"{key}_{comparison(a[key], b[key])}"] += 1
            ledger[f"{key}_left"] += a[key]
            ledger[f"{key}_right"] += b[key]
        for key in ("rss", "footprint", "growth_rss"):
            u, v = x["process"].get(key), y["process"].get(key)
            label = "missing" if u is None or v is None else comparison(u, v)
            physical[f"{key}_{label}"] += 1
    return dict(status=outcomes, agreement=agreement, paired_budget=ledger, process=physical)


def packed_check(scalar, packed):
    """A change of root source can change root admissions and the mandatory probes only."""
    if "logical" not in scalar or "logical" not in packed:
        return "partial"
    a, b = scalar["logical"], packed["logical"]
    source = {"root_keys", "root_requests", "root_declines"}
    accepted = b["root_requests"] > b["root_declines"]
    if accepted:
        source.update({"counts", "seeks"})
    if scalar["selection"] != packed["selection"] or any(a[k] != b[k] for k in a.keys() - source):
        return "different"
    return "accepted" if accepted else "declined" if b["root_requests"] else "unrequested"


def prices(jobs, lookup):
    """Keep complete work comparisons separate from accepted scalar responses."""
    completions, groups, paired = Counter(), {}, Counter()
    for job in jobs:
        rows = [lookup[job, mode] for mode in experiment.PRIMARY]
        paired[packed_check(rows[-1], lookup[job, "packed"])] += 1
        if any("logical" not in r for r in rows):
            completions["incomplete"] += 1
            continue
        try:
            work = charge.coupled(*(r["logical"] for r in rows))
        except ValueError:
            completions["invalid_work"] += 1
            continue
        verdict = matched(rows)
        if all(r["selection"] == "overflow" for r in rows):
            verdict = "all_overflow"
        completions[verdict] += 1
        summary = groups.setdefault(verdict, Counter())
        summary.update(work)
        for label in ("root", "reverse", "minimum"):
            summary[label + "_" + comparison(work[label], work["race"])] += 1
    return dict(comparisons=completions, prices=groups, packed=paired)


def summarize(jobs, evidence, lookup):
    modes = {m: breakdown([lookup[j, m] for j in jobs]) for m in MODES}
    edges = [("chain", "chain-race"), ("chain-reverse", "chain-race"),
             ("off", "chain-race"), ("chain-race", "packed")]
    pairs_by_mode = {x + " to " + y: pairs(jobs, lookup, x, y) for x, y in edges}
    return dict(assigned=len(jobs), evidence=Counter(evidence[j.key].tier for j in jobs),
                all_modes=Counter(matched([lookup[j, m] for m in MODES]) for j in jobs),
                modes=modes, paired=pairs_by_mode, probes=prices(jobs, lookup))


def report(checkout, folder, schedule, hdt=None, extra=None):
    jobs = list(experiment.jobs(checkout))
    plan = experiment.lock(jobs, read(schedule)["worker"])
    require(schedule.read_bytes() == encoded(plan))
    source = experiment.capture.OUT.parent / "wd-chain" / "registration.json"
    require(source.read_bytes() == encoded(experiment.register(jobs)))
    signed, evidence = chain_receipts.references(checkout, jobs, hdt, extra)
    manifest, lookup = restore(folder, jobs, plan, evidence)
    files = [(str(p.relative_to(folder)), digest(p.read_bytes())) for p in sorted(folder.rglob("*")) if p.is_file()]
    receipts = [(j.key, mode, lookup[j, mode]) for j in jobs for mode in MODES]
    return dict(registration=digest(source.read_bytes()), schedule=digest(encoded(plan)), manifest=manifest,
                reference=signed, receipts=digest(encoded(receipts)), archive=digest(encoded(files)),
                overall=summarize(jobs, evidence, lookup))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("checkout", "private", "schedule", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--hdt", type=Path)
    args = parser.parse_args()
    write(args.output, report(args.checkout, args.private, args.schedule, args.hdt))
