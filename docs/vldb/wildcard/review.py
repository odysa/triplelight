"""Reconcile wildcard intervals against the frozen subject and native evidence."""

import argparse
from collections import Counter
from pathlib import Path

from . import capture, packet
from .. import rescore
from ..output_limits import costs, identity_report, output_extension as update, subject_union
from audit_pack import parse, require
from factor_diagnostic import encoded, write
from prepare import digest

HISTORY = "c281b4511220839c0dd609b7a1a967aa32b53c50814b07ff9d6bdc820c52a05a"


def load(checkout, folder):
    probes = packet.inputs(checkout)
    raw = capture.PLAN.read_bytes()
    registration = parse(raw)
    require(digest(raw) == capture.REGISTERED and encoded(registration) == raw, "registration changed")
    transcript = (folder / "scan.out").read_bytes()
    receipt, estimates = capture.validate(probes, transcript, registration)
    require((folder / "capture.json").read_bytes() == encoded(receipt), "inconsistent measurements")
    published = capture.OUT / "capture.json"
    if published.exists():
        require(published.read_bytes() == encoded(receipt), "mismatch with released measurements")
    return receipt, estimates


def combine(sources, lower, estimates, receipt, parent):
    """Check both ends of every interval before using a new threshold or exact count."""
    proofs, _ = update.known(sources)
    exact, floors = {}, {}
    for key, record in estimates.items():
        low, high = record["lower"], record["upper"]
        proof = proofs[key]
        require(0 <= low <= high and high >= max(lower.get(key, 0), proof.floor() or 0),
                "known lower bound above upper bound")
        require(proof.exact is None or low <= proof.exact <= high, "prior exact answer outside interval")
        witness = sources.probes.get(key)
        require(witness is None or witness.lower <= high and (not witness.exact or witness.lower >= low),
                "native contradiction")
        if low == high:
            exact[key] = low
        elif low:
            floors[key] = low
    paired = update.append(sources, lower, "wildcard_exact", list(estimates), exact, parent, receipt)
    with_floors = identity_report.add(paired, floors, receipt, name="wildcard_floor")
    return with_floors, Counter(lower) | Counter(floors)


def exposure(keys, estimates, widths):
    distribution, baseline, floor = Counter(), Counter(), Counter()
    for key in keys:
        row = estimates[key]
        initial, low, high = row["baseline"], row["lower"], row["upper"]
        if low == high:
            distribution["exact"] += 1
        if high == 0:
            distribution["empty"] += 1
        if initial < low:
            distribution["raised"] += 1
        if initial <= costs.ROWS < low:
            distribution["crossed"] += 1
        if high <= costs.ROWS:
            distribution["within_rows"] += 1
        if low <= costs.ROWS < high:
            distribution["straddles"] += 1
        if initial > row["all_present"]:
            distribution["missing_parent"] += 1
        baseline.update(widths[key].price(initial))
        floor.update(widths[key].price(low))
    require(floor["row_cap"] + distribution["within_rows"] + distribution["straddles"] == len(keys),
            "unclassified interval")
    return dict(assigned=len(keys), membership=digest(encoded(sorted(keys))), intervals=distribution,
                baseline=baseline, wildcard=floor)


def history(sources, estimates, parent):
    proofs, labels = update.known(sources)
    meeting = [m for name, m in rescore.logs() if name.endswith("-meeting")]
    require(len(meeting) == 2, "different meeting assignments")
    refused = {k for k in sources.keys if all(m[k] == "memory_limit" for m in meeting)}
    remaining = {k for k in refused if labels[k] == "unresolved"}
    focus = set(estimates) & remaining

    def details(keys):
        return dict(count=len(keys), membership=digest(encoded(sorted(keys))),
                    history=Counter(labels[k] for k in keys), native=sum(k in sources.probes for k in keys),
                    exact=sum(proofs[k].exact is not None for k in keys))

    groups = {"focus": focus, "other": set(estimates) - focus, "all": set(estimates)}
    stages = {k: details(g) for k, g in groups.items()}
    actual = dict(stages, refused=len(refused), open=len(remaining), parent=parent)
    frozen = (capture.OUT / "history.json").read_bytes()
    require(digest(frozen) == HISTORY and frozen == encoded(actual), "different historical split")
    return groups


def summarize(checkout, folder):
    receipt, estimates = load(checkout, folder)
    widths = update.layout(checkout)
    sources, lower = subject_union.promote(checkout)
    prior = update.summarize(sources, lower, widths)
    anchor = digest(encoded(prior))
    groups = history(sources, estimates, anchor)
    results = {name: exposure(sorted(keys), estimates, widths) for name, keys in groups.items()}
    combined = combine(sources, lower, estimates, receipt, anchor)
    return dict(capture=receipt, stages=results, union=update.summarize(*combined, widths))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("checkout", "private", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    write(args.output, summarize(args.checkout, args.private))
