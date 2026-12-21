"""Replay exact legal projections in both directions, including read service and branch limits."""

import argparse
import csv
from functools import partial
from hashlib import sha256
from itertools import product
import io
import json
from pathlib import Path

from duplex_inputs import records, require
from duplex_adjacent import price, solve
from duplex_cut import optimize, scan
from duplex_paths import conflicts, legal, paths
from demand_inputs import extents
from demand_model import DENOM, REFERENCE
from demand_primary import cost
from demand_solver import bounded, unrestricted
from audit import archive, unpack
from yago_cases import encoded


PRICES = tuple((q, q, c) for q, c in product((100, 1000), (64, 256))) + ((100, 1000, 64), (1000, 100, 64))
MAX_CUTS = 31
SHAPES = ("scan", "family", "prefix", "packet")


def placement(chosen, ledger):
    canonical = [sorted(side) for side in chosen]
    location = sha256(encoded(canonical)).hexdigest()
    require(ledger.setdefault(location, canonical) == canonical, "placement collision")
    return location


def one_side(pair, kind, reuse=None):
    selected, gains = [], []
    for case in pair:
        if kind == "cut":
            choice = unrestricted(case)[0]
            charge = case.uncapped_charge
        elif kind == "separate":
            choice = case.independent()
            charge = None
        else:
            choice = bounded(case, reuse)
            charge = partial(case.batch_charge, reuse=reuse)
        selected.append(choice)
        gains.append(case.evaluate(choice, charge)["gain"] if charge else sum(case.margin[i] for i in choice))
    collisions = sum(i in selected[0] and j in selected[1] for i, j in conflicts(pair))
    return dict(gains=gains, collisions=collisions), selected


def primary(pair, chosen, reuse):
    parts = []
    for case, selection in zip(pair, chosen, strict=True):
        spans = list(extents(case.queries, range(len(case.local))))
        lengths = [REFERENCE if i in selection else length for i, length in enumerate(case.local)]
        donor = case.evaluate(selection, partial(case.batch_charge, reuse=reuse))["donor"]
        receipt = cost(case, selection, lengths, spans, donor, reuse)
        baseline = cost(case, frozenset(), case.local, spans, 0, reuse)
        parts.append(dict(lower=receipt["lower"], upper=receipt["upper"], ratio=receipt["fraction"],
                          inline=baseline["upper"], gain=baseline["upper"] - receipt["upper"],
                          deficit=baseline["lower"] - receipt["lower"]))
    return parts


def report(pair, chosen, gain, other, originals, ledger, strict, *, reuse=None):
    require(legal(pair, chosen) and gain >= max(other["gains"]), "missing one-way alternative")
    stored = [sum(case.local[i] - REFERENCE for i in ranks) for case, ranks in zip(pair, chosen, strict=True)]
    active = [sum(case.load[i] > 0 for i in ranks) for case, ranks in zip(pair, chosen, strict=True)]
    result = dict(other, selected=list(map(len, chosen)), active=active, stored=stored, gain=gain,
                  read_gain=gain - DENOM * sum(stored), lift=gain - max(other["gains"]),
                  strict_gain=price(strict, chosen, True), mixed=placement(chosen, ledger),
                  separate=placement(originals, ledger))
    if reuse is not None:
        result["primary"] = primary(pair, chosen, reuse)
        require(sum(item["deficit"] for item in result["primary"]) == gain, "primary decomposition")
    return result


def evaluate(pair, adjacent, ledger):
    result = {}
    for mode, service, reuse in (("separate", pair, None), ("fresh", pair, False), ("strict", pair, True),
                                 ("adjacent", adjacent, True)):
        chosen, gain = solve(service, reuse)
        if reuse is not None:
            alternative, checked = solve(service, reuse, general=True)
            require((gain, sum(map(len, chosen))) == (checked, sum(map(len, alternative))),
                    "general and specialized DP differ")
        other, labels = one_side(service, mode, reuse)
        result[mode] = report(service, chosen, gain, other, labels, ledger, pair, reuse=reuse)
    typed, floor, winning, proof = optimize(pair, MAX_CUTS)
    other, originals = one_side(pair, "cut")
    result["typed"] = report(pair, typed.chosen, typed.gain, other, originals, ledger, pair)
    result["typed"].update(nodes=typed.nodes, arcs=typed.arcs)
    result["raw"] = report(pair, winning, proof["best"], other, originals, ledger, pair)
    result["raw"].update(proof, floor_choice=placement(floor.chosen, ledger), floor=floor.gain,
                         typed_as_raw=scan(pair, typed.chosen)[0])
    order = [item["gain"] for item in result.values()]
    require(order == sorted(order), "service nesting failed")
    return result


def analyze(data):
    results = {}
    for graph, profile in records(data):
        items = []
        ledger = {}
        for shape in SHAPES:
            if graph == "sp2" and shape == "packet":
                continue
            prices = list(PRICES) + ([(0, 0, 64)] if shape == "scan" else [])
            for q0, q1, call in prices:
                pair = profile.problem(shape, (q0, q1), call)
                adjacent = profile.problem(shape, (q0, q1), call, True)
                services = evaluate(pair, adjacent, ledger)
                items.append(dict(shape=shape, q=[q0, q1], call=call, services=services))
            print(graph, shape, "complete", len(items), flush=True)
        components = list(paths(adjacent))
        results[graph] = dict(ledger=ledger, cells=items, conflicts=len(list(conflicts(adjacent))),
                              paths=len(components), longest=max(map(len, components)),
                              demands={shape: [sum(n for _, n in profile.requests(side, shape)) for side in (0, 1)]
                                       for shape in SHAPES if shape != "packet" or graph != "sp2"})
    return results


def table(results):
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("graph", "shape", "pos_weight", "osp_weight", "call", "service", "pos_only", "osp_only",
                     "conflicts", "pos_chosen", "osp_chosen", "pos_active", "osp_active", "pos_bytes", "osp_bytes",
                     "joint_gain", "lift", "read_gain", "strict_gain", "primary_gain", "gap", "cuts"))
    for label, data in sorted(results.items()):
        for case in data["cells"]:
            for method, item in sorted(case["services"].items()):
                capped = sum(x["gain"] for x in item["primary"]) if "primary" in item else ""
                writer.writerow((label, case["shape"], *case["q"], case["call"], method, *item["gains"],
                                 item["collisions"], *item["selected"], *item["active"], *item["stored"],
                                 item["gain"], item["lift"], item["read_gain"], item["strict_gain"],
                                 capped, item.get("gap", ""), item.get("cuts", "")))
    return output.getvalue().encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--pack", type=Path)
    group.add_argument("--compare", type=Path)
    args = parser.parse_args()
    source = args.folder / "profile.json.gz"
    journal = args.folder / "scores.json.gz"
    output = args.folder / "summary.csv"
    data = json.loads(args.pack.read_bytes()) if args.pack else unpack(source)
    if args.compare:
        require(data == json.loads(args.compare.read_bytes()), "changed profile")
    result = analyze(data)
    if args.pack:
        args.folder.mkdir(exist_ok=True)
        archive(data, source)
        archive(result, journal)
        with output.open("xb") as stream:
            stream.write(table(result))
    else:
        require(encoded(unpack(journal)) == encoded(result), "changed layout, audit or price")
        require(output.read_bytes() == table(result), "changed table")
    print("verified", sum(len(item["cells"]) for item in result.values()), "scenarios")
