"""Reproduce the measured geometry and optimal layouts, including every negative or tied comparison."""

import argparse
import csv
from functools import partial
import io
import json
from pathlib import Path

from route_anchors import SOURCE, digest, records, unpack
from route_cut import Design
from route_layout import Layout, Prices, Probe, require
from route_requests import anchors, validate
from route_scoring import Constraints, score, summarize
from audit import archive
from yago_cases import encoded


PAIRED = ((64, 86), (64, 0), (64, 22), (0, 22), (256, 278))
CONTROLS = ((64, 86), (64, 0))


def separate_keys(profile, shape):
    if shape == "singleton":
        for r in (0, 1):
            for i in range(len(profile.lengths[r])):
                yield Probe(osp=(i,)) if r else Probe(pos=(i,)), 1
    elif shape == "cross":
        for a, count in profile.requests(0, "packet"):
            for b, other in profile.requests(1, "packet"):
                yield Probe(a, b), count * other
    else:
        for r in (0, 1):
            for ranks, weight in profile.requests(r, shape):
                yield Probe(osp=ranks) if r else Probe(pos=ranks), weight


def panel(graph, profile, cases):
    layout = Layout(profile.lengths, profile.offers)
    design = Design(layout)
    catalog, results = {}, []
    combined = {"cold": Constraints(), "paired": Constraints(), "controls": Constraints()}

    def trial(mode, shape, call, lookup, jobs):
        user = Design(layout, shortcuts=False) if mode == "wildcard" else design
        result, rules = score(user, Prices(call, lookup), jobs, catalog)
        item = dict(result, mode=mode, shape=shape, call=call, lookup=lookup)
        if mode == "wildcard":
            require(result["local"]["floor"] == result["local"]["alternative"], "unexpected direct gain")
        if mode == "joint":
            combined["paired"].include(rules)
            if (call, lookup) == PAIRED[0]:
                combined["cold"].include(rules)
        if mode == "control":
            combined["controls"].include(rules)
        results.append(item)
        print(graph, shape, mode, call, lookup, result["selected"]["savings"],
              result["local"]["alternative"] - result["local"]["floor"], flush=True)

    require(set(cases) == {"mirror", "next"}, "missing anchor workloads")
    for shape in ("mirror", "next"):
        validate(layout, cases[shape])
        rows = cases[shape]["ranges"]
        for call, lookup in PAIRED:
            for mode in ("joint", "prefix", "wildcard", "independent"):
                if mode == "independent" and (call, lookup) != PAIRED[0]:
                    continue
                if mode == "wildcard" and (call, lookup) not in (PAIRED[0], PAIRED[-2], PAIRED[-1]):
                    continue
                factory = partial(anchors, layout, rows, wildcard=mode != "prefix",
                                  call=call, independent=mode == "independent")
                trial(mode, shape, call, lookup, factory)
    for shape in ("singleton", "scan", "family", "prefix", "packet", "cross"):
        if graph == "sp2" and shape in ("packet", "cross"):
            continue
        for call, lookup in CONTROLS:
            trial("control", shape, call, lookup, partial(separate_keys, profile, shape))

    combined["all"] = Constraints()
    for group in ("paired", "controls"):
        combined["all"].include(combined[group])
    robust = {name: summarize(design, group, catalog)[0] for name, group in combined.items()}
    return dict(cells=results, robust=robust, layouts=catalog)


def table(receipts):
    f = io.StringIO()
    out = csv.writer(f, lineterminator="\n")
    out.writerow(("graph", "shape", "mode", "call", "lookup", "direct", "alternative", "floor",
                  "saved", "omitted", "touched_omitted", "mappings", "inline_saved", "table_saved",
                  "cuts", "conditional", "factors", "sum_local_nodes", "peak_local_nodes", "global_nodes",
                  "indexed_saved", "indexed_omitted", "indexed_touched", "indexed_maps", "indexed_directory",
                  "indexed_inline_saved", "indexed_cuts"))
    for graph, evidence in sorted(receipts.items()):
        for cell in evidence["cells"]:
            local, chosen = cell["local"], cell["selected"]
            indexed = cell["indexed"]
            out.writerow((graph, cell["shape"], cell["mode"], cell["call"], cell["lookup"], local["direct"],
                          local["alternative"], local["floor"], chosen["savings"], chosen["omitted"],
                          chosen["active"], chosen["mappings"], cell["inline"]["savings"],
                          cell["full_table"]["savings"], len(chosen["cuts"]), cell["projected"]["conditional"],
                          local["factors"], local["vertices"], local["peak_vertices"], cell["global_nodes"], indexed["savings"],
                          indexed["omitted"], indexed["active"], indexed["mappings"], indexed["directory"],
                          cell["indexed_inline"]["savings"], len(indexed["cuts"])))
    return f.getvalue().encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--pack", type=Path)
    group.add_argument("--compare", type=Path)
    args = parser.parse_args()
    anchors_file = args.folder / "anchors.json.gz"
    receipts = args.folder / "receipts.json.gz"
    output = args.folder / "summary.csv"
    source = json.loads(args.pack.read_bytes()) if args.pack else unpack(anchors_file)
    require(source["source"] == digest(SOURCE) and set(source["cases"]) == {"compact", "expanded", "sp2"},
            "anchor panel differs from V9")
    if args.compare:
        require(source == json.loads(args.compare.read_bytes()), "anchor geometry changed")
    ledger = {label: panel(label, data, source["cases"][label]) for label, data in records(unpack(SOURCE))}
    if args.pack:
        args.folder.mkdir(exist_ok=True)
        archive(source, anchors_file)
        archive(ledger, receipts)
        with output.open("xb") as stream:
            stream.write(table(ledger))
    else:
        require(encoded(unpack(receipts)) == encoded(ledger), "changed route floor, layout or certificate")
        require(output.read_bytes() == table(ledger), "changed table")
    print("verified", sum(len(item["cells"]) for item in ledger.values()), "scenarios")
