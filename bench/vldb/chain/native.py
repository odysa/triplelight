"""Replay native scheduling counters against the preregistered graph roster."""

import gzip
import struct
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import chain
from pathlib import Path

from .model import evaluate, require
from .physical import budget, paid, probes, requests
from .protocol import ARMS, RESULTS, indexed, show


def line(world):
    graph, seeds, target = world
    fields = chain([len(seeds), len(graph), target], seeds, *(chain([len(row)], row) for row in graph))
    return " ".join(map(str, fields)) + "\n"


def request():
    return (line(world) for _, world in indexed())


def fingerprint(trace):
    digest = sha256()
    for v in trace.order:
        digest.update(struct.pack("<QQQ", v + 1, trace.reached[v], trace.passes[v]))
    return digest.hexdigest()


NAMES = ("Masked", "Layered", "ClosedFifo", "ClosedLayered")
SOURCE = "3f4e0318267467efde76a1dd59fff513f01b5969"


def counters(world, arm, trace):
    graph, seeds, target = world
    q = len(seeds)
    n = len(trace.order)
    peak, admitted, initialization = budget(q, n)
    seed_tests, alias_work = paid(graph, seeds) if arm >= 2 else (0, 0)
    units = dict(
        seeds=q,
        seeks=trace.seeks,
        probes=probes(requests(graph, seeds, arm), trace.order),
        initialization=initialization,
        arrivals=q + sum(len(graph[v]) * trace.passes[v] for v in trace.order),
        reductions=sum(m.bit_count() for m in trace.reached),
        transfers=n,
        seed_tests=seed_tests,
        alias_work=alias_work,
    )
    return dict(
        work=sum(units.values()),
        **units,
        peak=peak,
        admitted=admitted,
        reserved=0,
        refusals=0,
        target=trace.passes[target],
    )


def check(records, case, mode, row, trace):
    receipt = next(records, None)
    require(receipt is not None, "incomplete receipt")
    data = receipt.split("\t")
    prefix = [str(case), mode, "Complete"]
    require(data[:3] == prefix, f"trial {case}/{mode} failed or reordered")
    require(len(data) == len(row) + 4, "wrong number of columns")
    for key, reported in zip(row, data[3:-1], strict=True):
        require(reported == str(row[key]), f"trial {case}/{mode} {key}={reported} expected {row[key]}")
    require(data[-1] == fingerprint(trace), f"trial {case}/{mode} mask or pass count")


def trial(records, case, world, traces=None):
    rows = []
    graph, seeds, _ = world
    if traces is None:
        traces = evaluate(graph, seeds)
    for i, (mode, trace) in enumerate(zip(NAMES, traces, strict=True)):
        row = counters(world, i, trace)
        check(records, case, mode, row, trace)
        rows.append(row)
    return rows


def replay(raw):
    records = iter(raw.decode("ascii").splitlines())
    families = defaultdict(Counter)
    comparisons = defaultdict(Counter)
    peaks = []
    for case, (ticket, world) in enumerate(indexed()):
        kind = ticket[2]
        rows = trial(records, case, world)
        peaks.append(rows[0]["peak"])
        for arm, row in zip(ARMS, rows, strict=True):
            for group in (kind, "all"):
                label = f"{group}/{arm}"
                families[label].update(
                    attempts=1,
                    **{k: row[k] for k in ("seeks", "work", "seed_tests", "alias_work", "target")},
                )
                for metric in ("work", "seeks"):
                    side = (
                        "higher"
                        if row[metric] > rows[0][metric]
                        else "equal"
                        if row[metric] == rows[0][metric]
                        else "lower"
                    )
                    comparisons[label][f"{metric}_{side}"] += 1
    require(next(records, None) is None, "extra attempts")
    return dict(
        worker=SOURCE,
        replay_worker="d80bb53ea29bf4f0b066f87e37c24bd0f7152097",
        input_sha256=sha256("".join(request()).encode("ascii")).hexdigest(),
        raw_sha256=sha256(raw).hexdigest(),
        attempts=len(peaks) * len(ARMS),
        complete=len(peaks) * len(ARMS),
        peak_minimum=min(peaks),
        peak_maximum=max(peaks),
        totals=families,
        relative_to_fifo=comparisons,
    )


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["input", "replay", "derive"])
    parser.add_argument("raw", type=Path, nargs="?")
    args = parser.parse_args()
    if args.command == "input":
        print("".join(request()), end="")
        return
    target = RESULTS / "native.tsv.gz"
    if args.command == "derive":
        if args.raw is None:
            parser.error("supply the native raw TSV")
        raw = args.raw.read_bytes()
        data = replay(raw)
        with target.open("xb") as f:
            f.write(gzip.compress(raw, mtime=0))
    else:
        raw = gzip.decompress(target.read_bytes())
        data = replay(raw)
    show(data)


if __name__ == "__main__":
    main()
