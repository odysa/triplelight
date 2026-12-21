"""Registered byte forecasts for paired cold/warm OPTIONAL diagnostic trials."""
import argparse
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from pathlib import Path

from role_checks import require
from role_cost import Layout, charge, choose, first, packed, price, scalar, total
from role_ledger import gross
from role_release import DOMAINS, REGISTERED, REVISION, digest, read


WORKER = "d6920b4dbf7aa929c262112a81eac01c50e86b69"
DIRECTORY = 776
PRIOR = Path(__file__).resolve().parents[2] / "results/vldb-packed-roles/ordinary.json.gz"
FREE = 15 << 30


@dataclass(frozen=True)
class Arm:
    cache: int
    policy: str
    owners: bool = False
    span: bool = False
    boundary: str = "raw"

    def label(self):
        return "-".join([str(self.cache), self.policy] + (["owners"] if self.owners else []) +
                        (["span"] if self.span else []) + [self.boundary])

    def switches(self):
        flags = dict(TL_PACKED_LEDGER="serial", TL_PACKED_SCRATCH="roles",
                     TRIPLELIGHT_TRACE_BLOCK_CACHE="1")
        if self.policy == "cursor":
            flags["TL_REPR_INTERSECT"] = "cursor"
        if self.owners:
            flags["TL_PACKED_GUARD"] = "owners"
        if self.span:
            flags["TL_PACKED_TARGET_LIMIT"] = "span"
        if self.boundary != "raw":
            flags["TL_PACKED_BOUNDARY"] = self.boundary
        return flags


def controls():
    yield Arm(11, "cursor")
    yield Arm(12, "cursor")
    for policy in ("hybrid", "fence"):
        for owners in (False, True):
            for span in (False, True):
                yield Arm(11, policy, owners, span)
        for boundary in ("partial", "edges"):
            yield Arm(11, policy, True, True, boundary)
        for span in (False, True):
            yield Arm(12, policy, span=span)
    for boundary in ("raw", "partial", "edges"):
        yield Arm(11, "full", owners=True, boundary=boundary)


def cases():
    reg = read(PRIOR)["registration"]
    require(digest(reg) == REGISTERED, "changed prior panel")
    return [tuple(q["terms"]) for q in reg["queries"]]


def spec(terms):
    """A separate generator and integer bag oracle. Check the actual query digest at collection."""
    def clause(k):
        return "<urn:source> <urn:reverse> ?x" if k == "reverse" else f"?x <urn:{k}> <urn:tag>"
    query = ("SELECT (COUNT(*) AS ?n) WHERE { " + " . ".join(map(clause, terms))
             + " OPTIONAL { ?x <urn:w> ?u } OPTIONAL { ?x <urn:w> ?v } }")
    live = set.intersection(*(set(DOMAINS[key]) for key in terms))
    return dict(terms=list(terms), query=sha256(query.encode()).hexdigest(),
                live=len(live), answer=sum((1, 1, 4, 9)[i % 4] for i in live))


def capacity(cache, order):
    return max(0, gross(cache, order) - DIRECTORY)


def forecast(layout, sides, arm, repeat):
    """A model failure is a result. Do not tune these decisions on measured deltas."""
    anchor, rest = first(sides)
    baseline = scalar(layout, sides)
    guarded = not capacity(arm.cache, "pso") and not arm.owners
    off = arm.policy == "cursor" or guarded
    route = "scalar" if off else choose(sides, arm.policy)
    wanted = 0
    owner = None
    if route in ("adaptive", "fence", "window"):
        owner = anchor.order if len(rest) > 1 else rest[0].order
        wanted = (charge(layout, sides) if arm.span else
                  (340 << 10) + layout.bytes(anchor.frames()))
        if wanted > capacity(arm.cache, owner):
            route = "scalar"
    if route == "scalar":
        low = high = baseline["cost"] if not repeat else price(layout, ())
    else:
        low = packed(layout, sides, arm.policy, arm.boundary, repeat)["cost"]
        high = packed(layout, sides, arm.policy, "raw", repeat)["cost"] if arm.boundary == "partial" else low
    return dict(route=route, skipped=off, wanted=wanted, owner=owner, low=low, high=high,
                probes=baseline["probes"] if route == "scalar" else len(sides))


def model(layout, questions, arms):
    for i, question in enumerate(questions):
        sides = [layout.prefixes[k] for k in question["terms"]]
        for arm in arms:
            for repeat in range(2):
                yield (i, arm.label(), repeat), forecast(layout, sides, arm, repeat)


def register(panel, cases, arms):
    previous = read(PRIOR)
    layout = Layout(previous["setup"]["snapshot"])
    questions = list(map(spec, cases))
    if panel == "primary":
        require(previous["registration"]["queries"] == questions and len(arms) == 21, "primary drift")
    schedule, predictions = zip(*model(layout, questions, arms))
    names = [arm.label() for arm in arms]
    require(len(set(names)) == len(names) and len(set(schedule)) == len(schedule), "duplicate work")
    return dict(panel=panel, graph=previous["registration"]["graph"], queries=questions, arms=names,
                controls={arm.label(): dict(asdict(arm), switches=arm.switches()) for arm in arms},
                collector=REVISION, worker=WORKER, directory=DIRECTORY, free=FREE, attempts=len(schedule),
                schedule=digest(schedule), predictions=digest(predictions))


def primary():
    return register("primary", cases(), list(controls()))


def summarize(layout, questions, arms):
    summary = {}
    for (_, mode, repeat), row in model(layout, questions, arms):
        key = (mode, repeat)
        info = summary.setdefault(key, dict(bytes=0, reads=0, probes=0, admitted=0))
        aggregate = total(row["low"])
        for field in ("bytes", "reads"):
            info[field] += aggregate[field]
        info["probes"] += row["probes"]
        info["admitted"] += int(row["route"] != "scalar")
    return [[key, info] for key, info in summary.items()]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args()
    fixed = primary()
    if args.summary:
        graph = Layout(read(PRIOR)["setup"]["snapshot"])
        print(json.dumps(summarize(graph, fixed["queries"], list(controls())), indent=2))
    else:
        print(json.dumps(fixed, sort_keys=True, indent=2))
