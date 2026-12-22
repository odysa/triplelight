"""A92. Replay projected and flat reverse reads against the same A91 images."""

import argparse
from pathlib import Path

from evidence import RESULTS, require
from pipe_check import (
    ARCHIVE as CONTROL,
    GRAPHS,
    MODES,
    SYNTHETIC,
    record,
    rows_for,
    summarize,
    supported,
    validate,
)

PIN = "1fc9c995fd34a421023709cddd97a791e6026130"
ARCHIVE = RESULTS / "pipe-a92"


def accepts(_layout, query, mode, subjects):
    return supported("flat", query, mode, subjects)


def same_visit(a, b):
    # Only the compile-time size of the puller may change on the flat
    # path and in the untouched scalar control on the projected image.
    return a | {"receipt": a["receipt"][:-1]} == b | {"receipt": b["receipt"][:-1]}


def compare(layout, prior, current):
    head, builds, frozen, visits = current
    old, images, requests, baseline = prior
    for k in ("graph", "n", "pos", "spo", "subjects"):
        require(head[k] == old[k], k)
    require(frozen == requests and visits.keys() == baseline.keys(), layout)
    for build, body in builds.items():
        for k in ("config", "image", "size"):
            require(body[k] == images[build][k], (build, k))
    for key, batch in visits.items():
        for method in MODES if layout == "flat" else ("off",):
            require(same_visit(batch[method], baseline[key][method]), (layout, key, method))


def audit(graph, folder=ARCHIVE, data=None):
    rows = rows_for(graph, data) if data is not None or graph in SYNTHETIC else None
    results = {}
    for layout in ("flat", "stream"):
        prior = validate(CONTROL, layout, graph, None)
        current = validate(folder, layout, graph, rows, pin=PIN, admits=accepts)
        compare(layout, prior, current)
        results[layout] = current
    require(results["flat"][0]["driver"] == results["stream"][0]["driver"], graph)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", choices=GRAPHS)
    for label in ("output", "data", "stream", "flat", "driver"):
        parser.add_argument("--" + label, type=Path)
    args = parser.parse_args()
    if args.output and not all((args.data, args.stream, args.flat, args.driver)):
        parser.error("replay needs the input directory and three workers")
    for graph in (args.graph,) if args.graph else GRAPHS:
        if args.output:
            for layout in ("stream", "flat"):
                out = args.output / layout
                out.mkdir(parents=True, exist_ok=True)
                job = argparse.Namespace(data=args.data, builder=getattr(args, layout),
                                         driver=args.driver, output=out)
                record(graph, job, pin=PIN, flat=layout == "flat")
        summarize(graph, audit(graph, args.output or ARCHIVE, args.data))


if __name__ == "__main__":
    main()
