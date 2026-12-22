"""Re-use completed traversal counters to bound consecutive OPTIONAL chains off line."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from . import chain_receipts, chain_report, envelope, experiment, model, packet, parent_support, review
from ..cardinality import java
from factor_compressed_receipts import read
from factor_diagnostic import encoded, write
from factor_scope import parse, require
from prepare import digest

FOLDER = java.RESULTS / "wd-chain"
LAYERS = ("forced_finished", "race_only", "packed_only", "all_finished", "prefix_only", "combined")


def roles(query, shape):
    """For a single chain return each tail predicate and the position of its parent."""
    (first, suffix), = shape.chains
    _, arms = parse(query)
    child = first[2]
    seen, values = False, []
    for (atom,), _ in arms:
        if not seen:
            seen = atom == first
            continue
        s, p, o = atom
        if child not in (s, o):
            continue
        values.append((p, child == s))
        child = o if child == s else s
    require(seen and tuple(p for p, _ in values) == tuple(suffix))
    return tuple(values)


def inputs(checkout, private):
    receipt, cases = review.load(checkout, private)
    probe = packet.inputs(checkout)
    raw = (private / "scan.out").read_bytes()
    require(digest(raw) == receipt["raw"])
    _, answers = java.unpack(raw, len(probe.queries), "scan")
    values = [a["rows"] for a in answers]
    require(digest(encoded(values)) == receipt["vector"] and probe.checked(values) == cases)
    sizes = {entry.key: tuple(values[i] for i in entry.tails[0]) for entry in probe.entries if len(entry.tails) == 1}
    singles, targets = {}, []
    totals = {}
    for job, shape in model.cases(checkout):
        if job.key not in sizes:
            continue
        path = roles(job.query, shape)
        for (p, _), n in zip(path, sizes[job.key], strict=True):
            require(totals.setdefault(p, n) == n)
        if len(path) == 1:
            singles[job.key] = path[0]
        else:
            require(len(path) == 2)
            targets.append((path, tuple(cases[job.key]["cells"]), sizes[job.key]))
    jobs = list(experiment.jobs(checkout))
    require(len(singles) == len(jobs) == 67 and len(targets) == 4)
    require(all(j.inverse != singles[j.key][1] for j in jobs))
    return jobs, singles, targets, totals


def history(role, totals, readings):
    """Intervals may narrow because an owner prefix has been counted without finishing."""
    n = totals[role[0]]
    low, high = int(n > 0), n
    for record in readings:
        require(record["tail"] == n)
        owners, repeated = record["owners"], record["heavy"]
        require(0 <= repeated <= owners and owners + repeated <= n)
        low = max(low, owners)
        high = min(high, n - repeated)
        if record["reverse_finished"]:
            require(owners > 0)
            high = min(high, owners)
        require(low <= high)
    return low, high


def campaign(targets, totals, observed):
    estimates, counts, margins = [], Counter(), []
    for (first, last), cells, sizes in targets:
        same = first[0] == last[0]
        require(not same or first[1] != last[1])
        parents = history(first, totals, observed.get(first, []))
        minimum = history(last, totals, observed.get(last, []))[0]
        previous = envelope.optimize(cells, [sizes])[:2]
        low, high = parent_support.bound(cells, sizes, parents, minimum, same)
        require(previous[0] <= low <= high <= previous[1])
        counts["assigned"] += 1
        counts["stronger_upper" if high < previous[1] else "unchanged_upper"] += 1
        counts["stronger_lower"] += low > previous[0]
        ratio = previous[1] * 1000 // high if high else None
        margins.append([previous[1].bit_length(), high.bit_length(), ratio])
        estimates.append((parents, minimum, low, high))
    return dict(groups=counts, ratios=sorted(margins), evidence=digest(encoded(estimates)))


def eligible(job_rows):
    complete = [r for r in job_rows if r.get("status") == "ok" and r.get("shutdown") == "complete"]
    require(all(r["answer"] in {"consistent", "exact"} for r in complete))
    require(len({r["number"] for r in complete}) <= 1)
    linked = [r for r in complete if r.get("selection") == "accepted"]
    require(all(r["support"] in {"weighted_support", "unit_counts"} for r in linked))
    return linked


def transfer(jobs, singles, targets, totals, lookup):
    filters = {mode: Counter() for mode in chain_report.MODES}
    observed = {layer: defaultdict(list) for layer in LAYERS}
    agreed = {j: eligible([lookup[j, m] for m in chain_report.MODES]) for j in jobs}
    for mode in chain_report.MODES:
        for job in jobs:
            r = lookup[job, mode]
            if r not in agreed[job]:
                filters[mode]["other"] += 1
                continue
            work = r["logical"]
            if not work["owners"]:
                filters[mode]["no_exposure"] += 1
                continue
            role = singles[job.key]
            require(mode in {"chain-reverse", "chain-race", "packed"})
            complete = bool(work["reverse_finished"])
            filters[mode]["complete" if complete else "prefix"] += 1
            if mode == "chain-reverse":
                require(complete)
                observed["forced_finished"][role].append(work)
            else:
                observed["race_only" if mode == "chain-race" else "packed_only"][role].append(work)
            observed["all_finished" if complete else "prefix_only"][role].append(work)
            observed["combined"][role].append(work)
        require(sum(filters[mode].values()) == len(jobs))
    layers = {}
    for name, readings in observed.items():
        for role, rows in readings.items():
            history(role, totals, rows)
        layers[name] = dict(directions=len(readings), **campaign(targets, totals, readings))
    return dict(events=filters, layers=layers)


def report(checkout, private, folder=None):
    jobs, singles, targets, totals = inputs(checkout, private)
    schedule = FOLDER / "schedule.json"
    plan = experiment.lock(jobs, read(schedule)["worker"])
    require(schedule.read_bytes() == encoded(plan))
    sizes = Counter(singles.values())
    support = [(sizes[q], sizes[r], q[0] == r[0]) for (q, r), _, _ in targets]
    registration = dict(schedule=digest(encoded(plan)), layers=list(LAYERS), roles=len(sizes), single_jobs=len(singles),
                        coverage=sorted(support), prior=campaign(targets, totals, {}))
    if folder is None:
        return registration
    require((FOLDER / "support-plan.json").read_bytes() == encoded(registration))
    baseline = chain_report.report(checkout, folder, schedule, private)
    require((FOLDER / "report.json").read_bytes() == encoded(baseline))
    _, refs = chain_receipts.references(checkout, jobs, private)
    _, lookup = chain_report.restore(folder, jobs, plan, refs)
    return dict(prior=digest(encoded(registration)), native=digest(encoded(baseline)),
                conditional=transfer(jobs, singles, targets, totals, lookup))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("checkout", "private", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--native", type=Path)
    args = parser.parse_args()
    write(args.output, report(args.checkout, args.private, args.native))
