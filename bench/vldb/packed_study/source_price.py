"""Bound incremental source savings on the measured clipped panel. No repeated worker runs."""
import argparse
from collections import Counter
from dataclasses import asdict, replace
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

from clip_physical import phases, work
from clip_plan import panels
from clip_price import shape
from overlap_graph import DOMAINS, Layout, nt, oracle
from role_checks import records, require
from role_release import read
from source_span import Offer, Replay, best, charge, frontier


PIN = "d660c178c9deb72058d3ac40c98f223909a044e186c486fbc4940e3b1c4cf30b"
RENTS = (0, 1, 2, 4, 8, 16)


def values(group):
    total = sum(group, Counter())
    return dict(payload=total["bytes"], calls=total["reads"], source_bytes=total["source_bytes"],
                eligible=total["packed"], visits=total["visits"], hits=total["saved_scope"],
                occupied=total["source"], peak=max(v["high"] for v in group),
                high=total["high"], source=group[-1]["source"], resident=group[-1]["resident"],
                reclaimed=total["reclaimed"])


def compare(before, after):
    a, b = values(before), values(after)
    change = dict(saved=a["payload"]-b["payload"], calls=a["calls"]-b["calls"],
                  direct=a["source_bytes"]-b["source_bytes"], source=b["source"],
                  peak=b["peak"]-a["peak"], occupancy=b["occupied"], replays=b["hits"],
                  reclaimed=b["reclaimed"],
                  target_resident=b["resident"]-a["resident"]-b["source"])
    charge = [(v["paid"], w["paid"]) for v, w in zip(before, after, strict=True)]
    change["lost"] = sum(bool(p) and not q for p, q in charge)
    change["extra_visits"] = b["visits"]-a["visits"]
    change["gained"] = sum(not p and bool(q) for p, q in charge)
    change["more"] = int(change["saved"] < 0)
    change["less"] = int(change["saved"] > 0)
    return change


def baseline(item, graph, members, calls):
    _, budget, _, _, _ = item["job"]
    require(item["status"] == "ok", "incomplete physical sequence")
    replay = Replay(graph, members, budget, 4, "baseline")
    replies = records(item["samples"])["sample"]
    held = 0
    for (keys, info), reply, logged in zip(calls, replies, phases(item, budget), strict=True):
        answer = oracle(keys)
        require((reply["digest"], reply["count"]) == (answer["digest"], answer["count"]), "wrong IDs")
        stats = work(reply, logged, budget, "combined", held)
        held = stats["resident"]
        replay.step(keys, info, (stats, logged))
    return replay


def verify_choices(graph, members, budget, calls, before):
    """Run each feasible fixed-route capture through the physical memo and cache model."""
    schedules = 0
    for price in frontier(before.trace):
        after = Replay(graph, members, budget, 4, "fixed", schedule=price["at"])
        for keys, info in calls:
            after.step(keys, info)
        diff = compare(before.work, after.work)
        require((diff["saved"], diff["calls"], diff["occupancy"], diff["source"]) ==
                (price["saved"], price["reads"], price["occupancy"], price["resident"]),
                "changed source or boundary work")
        for a, b in zip(before.work, after.work, strict=True):
            require(a["paid"] == b["paid"] and a["resident"] == b["resident"] - b["source"]
                    and a["visits"] == b["visits"] and a["seeks"] == b["seeks"], "route changed")
        schedules += 1
    return schedules


def adversary(narrow):
    """Construct a grant collision. These orders are separate from the measured trial."""
    if narrow:
        domains = dict(DOMAINS, zeta=range(0, 538*64, 64))
        a, b = ("dense", "middle", "lower"), ("zeta", "all")
    else:
        domains = DOMAINS
        a, b = ("shifted", "middle", "lower"), ("stride", "middle")
    graph = Layout(domains=domains)
    members = {k: frozenset(s.values) for k, s in graph.lists.items()}
    density = 1 if narrow else 2
    sequences = {}
    for mode in ("baseline", "eager", "protect", "defer", "spare"):
        replay = Replay(graph, members, 11, density, mode)
        for names in (a, b, a, b):
            replay.step(names, shape(names, graph, "coverage"))
        sequences[mode] = [dict(row) for row in replay.work]
    raw = nt(domains=domains)
    return dict(graph=sha256(raw).hexdigest(), rows=raw.count(b"\n"), density=density,
                calls=[oracle(q, domains=domains) for q in (a, b)], scenarios=sequences)


def rent_interval(documents):
    """Intersect the exact linear inequalities for spare against every d=4 schedule."""
    lower, upper = Fraction(0), None
    witnesses = {}
    for item in documents:
        spare = item["choices"].get("d1-spare", {})
        occupied, saved = spare.get("occupancy", 0), spare.get("saved", 0)
        achieved = False
        for choice in frontier([Offer(**o) for o in item["offers"]]):
            dw = choice["occupancy"] - occupied
            gain = choice["saved"] - saved
            witness = dict(cell=item["cell"], delta_bytes=gain, delta_occupancy=dw)
            if dw == 0:
                require(gain <= 0, "equal credit dominates spare")
                achieved |= gain == 0
            elif dw > 0 and Fraction(gain, dw) > lower:
                lower = Fraction(gain, dw)
                witnesses["lower"] = witness
            elif dw < 0 and (upper is None or Fraction(gain, dw) < upper):
                upper = Fraction(gain, dw)
                witnesses["upper"] = witness
        require(achieved, "spare changed the fixed route")
    require(upper is not None and lower <= upper, "no bounded optimality interval")
    return dict(lower=str(lower), upper=str(upper), witnesses=witnesses)


def study(path):
    require(sha256(path.read_bytes()).hexdigest() == PIN, "wrong physical archive")
    panel = read(path)
    graph = Layout(panel["setup"]["snapshot"])
    cases = panels(graph)
    members = {name: frozenset(s.values) for name, s in graph.lists.items()}
    shapes = {}
    documents = []
    summary = {}

    def add(name, label, data):
        stats = summary.setdefault(name + "-" + label, Counter())
        stats.update(data)

    for item in panel["samples"]:
        _, budget, group, arm, i = item["job"]
        if arm != "combined":
            continue
        name = f"{budget}-{group}"
        pair = cases[group][i]
        driver = {pair[k][0] for k in ("a", "b")}
        require(not driver.intersection((*pair["a"][1:], *pair["b"][1:])), "interchangeable roles")
        calls = []
        for key in "abab":
            query = tuple(pair[key])
            if query not in shapes:
                shapes[query] = shape(query, graph, "coverage")
            calls.append((query, shapes[query]))
        before = baseline(item, graph, members, calls)
        add(name, "baseline", values(before.work))
        policies = {}
        for density in (1, 2, 4):
            trace = [offer if charge(graph.lists[offer.source], density) else replace(offer, price=0)
                     for offer in before.trace]
            choices = list(frontier(trace))
            for rent in RENTS:
                label = f"d{density}-rent{rent}"
                choice = best(choices, rent)
                add(name, label, {k: v for k, v in choice.items() if k != "at"})
                if choice["at"]:
                    policies[label] = choice
            for mode in ("eager", "protect", "defer", "spare"):
                label = f"d{density}-{mode}"
                after = Replay(graph, members, budget, density, mode)
                for keys, info in calls:
                    after.step(keys, info)
                delta = compare(before.work, after.work)
                add(name, label, delta)
                if any(delta.values()):
                    policies[label] = delta
        schedules = verify_choices(graph, members, budget, calls, before)
        documents.append(dict(cell=[budget, group, i], schedules=schedules,
                              offers=list(map(asdict, before.trace)), choices=policies))
    require(len(documents) == 96, "wrong sequence count")
    require(len({tuple(d["cell"]) for d in documents}) == 96, "duplicate cell")
    return dict(post_hoc=True, controls=documents, totals=summary, interval=rent_interval(documents),
                challenges=[adversary(True), adversary(False)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    args = parser.parse_args()
    print(json.dumps(study(args.receipt), sort_keys=True, indent=2))
