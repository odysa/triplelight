"""Recompute native attempts from the assignment, ledger, trace, and complete ID worker replies."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from . import comparison, packet, scope, trials, verification
from audit_pack import STORE, require, sha
from factor_compressed_receipts import read
from factor_diagnostic import encoded, write
from prepare import digest
from run import TRIPLES


def independent(checkout, folder):
    if folder is None:
        return {}, {}
    report = verification.summarize(checkout, folder)
    jobs, _, _ = packet.choose(checkout)
    answers = verification.accepted(checkout, report)
    return {digest(jobs[k].query): v for k, v in answers.items()}, report


def cohort(pairs):
    modes, counts, checks = defaultdict(list), Counter(), Counter()
    for pair in pairs:
        require(set(pair) == set(scope.MODES), "incomplete pair")
        for mode in scope.MODES:
            modes[mode].append(pair[mode])
        counts[" to ".join(pair[m]["status"] for m in scope.MODES)] += 1
        checks[" to ".join(pair[m]["check"] for m in scope.MODES)] += 1
    return dict(assigned=len(pairs), arms={m: comparison.aggregate(rows) for m, rows in modes.items()},
                transitions=counts, evidence=checks)


def review(private, schedule, jobs, answers):
    require((private / "schedule.json").read_bytes() == encoded(schedule), "different worker plan")
    receipt = read(private / "complete.json")
    tool = receipt["worker"]
    require(set(tool) == {"revision", "sha256"} and tool["revision"] == schedule["worker"]
            and sha(tool["sha256"]), "wrong source")
    sealed, states, groups, ordered = [], Counter(), {}, []
    covered = set()
    stop = None
    for i, (mode, query) in enumerate(scope.order(jobs)):
        folder = private / f"{i:03}"
        item = read(folder / "raw.json")
        stamp = trials.stamp(folder, item)
        sealed.append(stamp)
        key = digest(query.query)
        if key in answers:
            require(query.expected is None and not query.scalar, "misaligned independent answer")
            covered.add(key)
        row = comparison.score(folder, item, query, mode, answers.get(key))
        outcome = row["status"]
        states[outcome] += 1
        if outcome in ("space", "window"):
            require(stamp[1:] == [None, None], "skipped child had records")
            stop = stop or outcome
        require(stop is None or outcome == stop, "resumed after stop")
        group = "mirrors" if query.scalar else query.family
        pair = groups.setdefault(group, {}).setdefault(key, {})
        require(mode not in pair, "worker repeated an assignment")
        pair[mode] = row
        ordered.append(row)
    require(covered == set(answers) and len(ordered) == schedule["attempts"], "incomplete assignment")
    require(receipt == dict(worker=tool, source=dict(manifest=STORE, triples=TRIPLES),
                            schedule=digest(encoded(schedule)), states=states,
                            responses=digest(encoded(sealed))), "incomplete or changed run")
    return dict(capture=receipt, observations=digest(encoded(ordered)),
                comparisons={k: cohort(p.values()) for k, p in groups.items()})


def summarize(checkout, private, reference=None):
    plan = read(trials.SCHEDULE)
    require(plan == trials.register(checkout, plan["worker"]), "different scope")
    jobs, _ = scope.cohort(checkout)
    fallback, evidence = independent(checkout, reference)
    native = review(private, plan, jobs, {})
    if not evidence:
        return native
    typed = review(private, plan, jobs, fallback)
    require(typed["capture"] == native["capture"], "replay changed")
    return dict(primary=digest(encoded(native)), independent=digest(encoded(evidence)), accepted=len(fallback), **typed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("checkout", "private", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--reference", type=Path)
    args = parser.parse_args()
    write(args.output, summarize(args.checkout, args.private, args.reference))
