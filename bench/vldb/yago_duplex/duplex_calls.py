"""A cold read lower bound for arbitrary choices at a fixed primary order and symmetric call price."""

import argparse
from bisect import bisect_right
from dataclasses import dataclass
from fractions import Fraction
from itertools import accumulate
from pathlib import Path

from duplex_inputs import records, require
from demand_barrier import FRAME_MAX, READ_CAP, intervals, paths, summarize
from demand_inputs import Scene
from demand_model import PRIMARY_LIMIT, REFERENCE
from demand_primary import split
from audit import unpack
from yago_cases import encoded


@dataclass(frozen=True)
class Offer:
    rank: int
    delta: int
    common: int
    joins: bool


def sequence(scene):
    """Split a donor path whenever logical contiguity fails. Bound each fragment's primary effect."""
    for run in paths(scene, {"links": []}, "unlimited"):
        require(len(run) * REFERENCE < READ_CAP - FRAME_MAX + 1 and
                sum(scene.primary[i] - REFERENCE for i in run) <= READ_CAP - 3 * (FRAME_MAX - 1),
                "component too large for one-call restoration")
        previous = None
        for rank in run:
            need = scene.offers[rank]
            delta = sum(scene.donors[j] for j in need) - (scene.primary[rank] - REFERENCE)
            common = scene.donors[need[0]] if previous is not None else 0
            yield Offer(rank, delta, common, previous is not None and rank == previous + 1)
            previous = rank


def measure(scene, selected):
    """Independently rebuild every charged donor and count maximal directed runs."""
    ranks = set(selected)
    donors = {j for i in ranks for j in scene.offers[i]}
    excess = sum(scene.donors[j] for j in donors) - sum(scene.primary[i] - REFERENCE for i in ranks)
    runs = len(ranks)
    for i in ranks:
        if i - 1 in ranks and scene.offers[i - 1][-1] == scene.offers[i][0]:
            runs -= 1
    return excess, runs


def minimum(scene, items, price, *, reserve=False):
    """Minimum lower bound over nonempty subsets. Use fragment counts or a staging-byte allowance."""
    unit = PRIMARY_LIMIT - READ_CAP + 1 if reserve else 1
    p, q = price.numerator, price.denominator * unit
    # States are unused, used but ending inline, and ending with a projection.
    costs = {0: 0}
    back = []
    for item in items:
        choices = {0: (0, 0)}
        for state, value in costs.items():
            if state:
                skip = value, state
                if 1 not in choices or skip < choices[1]:
                    choices[1] = skip
            delta = item.delta - (item.common if state == 2 else 0)
            new = scene.primary[item.rank] - REFERENCE if reserve else int(state != 2 or not item.joins)
            take = value + q * delta - p * new, state
            if 2 not in choices or take < choices[2]:
                choices[2] = take
        costs = {state: v for state, (v, _) in choices.items()}
        back.append({state: predecessor for state, (_, predecessor) in choices.items()})
    scaled, state = min((value + p * unit, k) for k, value in costs.items() if k)
    selected = []
    for item, trace in zip(reversed(items), reversed(back), strict=True):
        if state == 2:
            selected.append(item.rank)
        state = trace[state]
    excess, runs = measure(scene, selected)
    saved = sum(scene.primary[i] - REFERENCE for i in selected)
    debit = saved if reserve else runs
    require(scaled == q * excess - p * (debit - unit), "inconsistent witness price")
    return dict(scaled=scaled, scale=q, price=[p, price.denominator], ranks=sorted(selected),
                excess=excess, fragments=runs, displaced=saved)


def certificate(scene):
    require(all(REFERENCE < width <= FRAME_MAX for width in scene.primary), "unexpected local width")
    entries = list(sequence(scene))
    require(bool(entries), "no active offers")
    base = minimum(scene, entries, Fraction(0))
    check = minimum(scene, entries, Fraction(256))
    require(READ_CAP >= 2 * FRAME_MAX, "insufficient room for restoration bound")
    allowance = [minimum(scene, entries, Fraction(c), reserve=True) for c in (32, 64, 256)]
    result = dict(free_calls=base, priced_calls=check, reserved=allowance)
    if base["scaled"] <= 0:
        return dict(result, outcome="payload_bound_fails")
    excess, runs = measure(scene, [entries[0].rank, entries[-1].rank])
    if runs < 2:
        require(len(entries) <= 2, "unexpected endpoint adjacency")
        return dict(result, outcome="positive_all_prices")
    price = Fraction(excess, runs - 1)
    trials = []
    while True:
        step = minimum(scene, entries, price)
        trials.append(step)
        require(step["scaled"] <= 0 and step["fragments"] >= 2, "missing ratio witness")
        if not step["scaled"]:
            break
        price = Fraction(step["excess"], step["fragments"] - 1)
    return dict(result, outcome="positive_below", threshold=[price.numerator, price.denominator], trials=trials)


def probes(scene, case):
    """Seek a one-call projected span reversing the claim when both primary budgets are equal."""
    prefix = list(accumulate(scene.primary, initial=0))
    examples = []
    for donor, saved, run, start, end in intervals(scene, paths(scene, {"links": list(case.links)}, "strict")):
        if donor >= saved:
            continue
        selected = run[start:end]
        charge = case.batch_charge(set(selected), selected, reuse=True)
        require(charge == donor + case.limits.call, "witness requires multiple donor reads")
        choices = []
        for a in range(selected[0] + 1):
            b = max(selected[-1] + 1, bisect_right(prefix, prefix[a] + READ_CAP))
            if b < len(prefix) and prefix[b] - prefix[a] <= READ_CAP + saved:
                choices.append((b - a, a, b))
        if choices:
            _, a, b = min(choices)
            original = prefix[b] - prefix[a]
            require(len(list(split(prefix, a, b, READ_CAP))) == 1 and
                    original - saved <= READ_CAP and original <= PRIMARY_LIMIT, "constructed call count")
            examples.append(dict(selected=selected, first=a, end=b, starts=len(choices), native=original,
                                 projected=original-saved, donor=donor, same_cap_gain=saved-donor,
                                 same_budget_gain=saved-charge))
    return examples


def payload_ratios(scene, strict):
    """Record both compulsory-payload witnesses in logical primary order."""
    profile = {"scatter": range(len(scene.primary)), "links": strict}
    results = {}
    for mode in ("strict", "unlimited"):
        audit = summarize(scene, profile, mode)
        results[mode] = {k: audit[k] for k in ("ratio", "witness", "minimum", "intervals")}
    return results


def analyze(data):
    result = {}
    for graph, profile in records(data):
        result[graph] = {}
        for name, case in zip(("pos", "osp"), profile.problem("scan", (1000, 1000), 64, True), strict=True):
            scene = Scene(case.local, case.lengths, case.offers, frozenset())
            value = certificate(scene)
            strict = profile.profiles[0]["links"] if name == "pos" else ()
            value["payload"] = payload_ratios(scene, strict)
            require(value["payload"]["unlimited"]["minimum"]["deficit"] == value["free_calls"]["scaled"],
                    "payload-only dynamic program differs from enumeration")
            value["adversarial"] = probes(scene, case)
            result[graph][name] = value
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--pack", action="store_true")
    args = parser.parse_args()
    proof = analyze(unpack(args.folder / "profile.json.gz"))
    path = args.folder / "calls.json"
    if args.pack:
        with path.open("xb") as stream:
            stream.write(encoded(proof))
    else:
        require(path.read_bytes() == encoded(proof), "changed call certificate")
    for graph, roles in proof.items():
        for role, value in roles.items():
            print(graph, role, value["outcome"], value.get("threshold"), value["priced_calls"]["scaled"])
