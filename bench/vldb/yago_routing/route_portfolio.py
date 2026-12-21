"""Independently replay each selected indexed portfolio against all constituent read optima."""

import argparse
from pathlib import Path

from route_cut import Design, Placement, solve
from route_layout import Layout, Prices, REFERENCE, require
from route_report import PAIRED, SOURCE, anchors, digest, encoded, records, separate_keys, unpack, validate
from route_scoring import fingerprint
from route_verify import Journal


def recover(design, evidence, entry):
    key = entry["placement"]
    packed = evidence["layouts"][key]
    require(fingerprint(packed) == key, "placement identity")
    omitted, mappings = (frozenset(tuple(k) for k in packed[label]) for label in ("omitted", "mappings"))
    require(len(omitted) == entry["omitted"] and len(mappings) == entry["mappings"]
            and omitted <= mappings <= design.omit.keys(), "invalid mapped ranks")
    layout = design.layout
    require(all((1 - r, j) not in omitted for r, i in omitted for j in layout.offers[r][i]),
            "non-native donor")
    gain = sum(layout.lengths[r][i] for r, i in omitted)
    paid = REFERENCE * len(mappings) + design.directory(mappings)
    require(entry["savings"] == gain - paid, "portfolio byte count")
    return Placement(omitted, mappings, gain - paid)


def members(evidence, group):
    for cell in evidence["cells"]:
        price = cell["call"], cell["lookup"]
        if (cell["mode"] == "joint" and (group in ("paired", "all") or (group == "cold" and price == PAIRED[0]))
                or cell["mode"] == "control" and group in ("controls", "all")):
            yield cell


def verify(layout, profile, source, evidence, group):
    design = Design(layout)
    entry = evidence["robust"][group]["indexed"]
    selected = recover(design, evidence, entry)
    outcomes, touched = [], set()
    for cell in members(evidence, group):
        shape = cell["shape"]
        prices = Prices(cell["call"], cell["lookup"])
        if cell["mode"] == "control":
            jobs = separate_keys(profile, shape)
        else:
            jobs = anchors(layout, source[shape]["ranges"], wildcard=True, call=prices.call)
        journal = Journal()
        total = 0
        for probe, weight in jobs:
            plan = solve(design, probe, prices, selected)
            journal.add(design, probe, plan, prices, selected, weight)
            total += plan.price * weight
            touched.update((r, i) for r, ranks in enumerate(probe.requested) for i in ranks)
        require(total == cell["local"]["floor"], "missed a component minimum")
        outcomes.append(dict(shape=shape, call=prices.call, lookup=prices.lookup,
                             floor=total, **journal.receipt(total, prices)))
    require(len(touched & selected.omitted) == entry["active"] and outcomes, "incorrect active set")
    return dict(placement=entry["placement"], savings=selected.savings, cells=outcomes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--pack", action="store_true")
    args = parser.parse_args()
    data = unpack(args.folder / "anchors.json.gz")
    receipts = unpack(args.folder / "receipts.json.gz")
    require(data["source"] == digest(SOURCE), "wrong anchor geometry")
    result = {}
    for graph, profile in records(unpack(SOURCE)):
        layout = Layout(profile.lengths, profile.offers)
        source = data["cases"][graph]
        for family in ("mirror", "next"):
            validate(layout, source[family])
        result[graph] = {}
        for group in ("cold", "paired", "controls", "all"):
            audit = verify(layout, profile, source, receipts[graph], group)
            result[graph][group] = audit
            print(graph, group, len(audit["cells"]), audit["savings"], flush=True)
    file = args.folder / "portfolios.json"
    if args.pack:
        with file.open("xb") as stream:
            stream.write(encoded(result))
    else:
        require(file.read_bytes() == encoded(result), "portfolio plans changed")
