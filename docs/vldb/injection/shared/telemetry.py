"""Retain full paired trace records and compare the two positive-join atom orders."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from . import parity, trial
from ...cardinality.capture import canonical
from audit_pack import parse, require, same
from prepare import digest

ORDERS = ("parity", "bind-first")
MODES = ("bound_ids", "bound_owned", "bound_http")
EXTRA = {"input_bytes", "scratch_bytes", "filter_ns", "group_ns", "replay_ns"}
FIELDS = set(("v strategy eligible reason rows sources targets pairs plus inverse predicate_known "
              "events seeks edges rounds scheduler_ns fallback counts probe_ns peak_bytes "
              "pruned_edges gap_hits walk_hits trace_omitted").split())


def capture(original, reordered, destination):
    groups = {}
    for label, directory in zip(ORDERS, [original, reordered], strict=True):
        graphs = {}
        for graph, *_ in parity.fixtures():
            reports = {}
            for mode in MODES:
                source = (directory / graph / (mode + ".jsonl")).read_bytes()
                rows = [parse(line) for line in source.splitlines()]
                require(all(r.keys() == FIELDS or r.keys() == (FIELDS | EXTRA) for r in rows), "unexpected field")
                reports[mode] = dict(sha256=digest(source), jsonl=source.decode("utf-8"))
            graphs[graph] = reports
        groups[label] = graphs
    with destination.open("xb") as output:
        output.write(gzip.compress(canonical(groups), mtime=0))


def summarize(rows):
    counts = Counter()
    reasons = Counter()
    for r in rows:
        require(r["v"] == 1 and r["strategy"] == "paired" and not r["trace_omitted"], "unexpected strategy")
        counts["records"] += 1
        for name in ("eligible", "fallback", "events", "edges", "seeks", "rounds"):
            counts[name] += int(r[name])
        reasons[r["reason"]] += 1
    return dict(status="present", activity=counts, reasons=reasons)


def describe(values):
    numbers = sorted(values)
    points = {f"p{q}": numbers[(q*len(numbers) - 1)//100] if numbers else None for q in (50, 95, 99, 100)}
    return dict(samples=len(numbers), total=sum(numbers), **points)


def compare(path, source):
    groups = parse(gzip.decompress(path.read_bytes()))
    require(groups.keys() == set(ORDERS), "order coverage")
    required = {name for name, *_ in parity.fixtures()}
    stats = {}
    expected = {}
    signatures = {}
    for label in ORDERS:
        prior = groups[label]
        receipt = parse(gzip.decompress((source / (label + ".json.gz")).read_bytes()))
        trial.verify(receipt, bind_first=(label == "bind-first"))
        require(prior.keys() == required, "graph coverage")
        pooled = {m: [] for m in MODES}
        for name, modes in prior.items():
            require(modes.keys() == set(MODES), "arm coverage")
            info = receipt["graphs"][name]
            bags = info["metadata"]["expected"]
            require(expected.setdefault(name, bags) == bags, "different expected bags")
            for mode, data in modes.items():
                raw = data["jsonl"].encode("utf-8")
                require(digest(raw) == data["sha256"], "changed log")
                rows = [parse(line) for line in raw.splitlines()]
                require(all(r.keys() == FIELDS or r.keys() == (FIELDS | EXTRA) for r in rows), "field drift")
                require(same(summarize(rows), info["arms"][mode]["trace"]), "trace drift")
                pooled[mode].extend(rows)
                signatures[label, name, mode] = tuple(r["reason"] for r in rows)

        stats[label] = {}
        for mode, events in pooled.items():
            valid = [r for r in events if r["eligible"]]
            details = {k: describe(r[k] for r in valid) for k in ("rows", "edges", "events", "seeks",
                                                                    "rounds", "scheduler_ns", "probe_ns")}
            stats[label][mode] = dict(totals=summarize(events), eligible=details,
                                      max_peak_bytes=max(r["peak_bytes"] for r in events),
                                      structural=digest(canonical([{k: v for k, v in row.items()
                                                                    if not k.endswith("_ns")} for row in events])))
    transitions = {}
    for mode in MODES:
        pairs = Counter()
        for name in sorted(required):
            left, right = (signatures[label, name, mode] for label in ORDERS)
            pairs.update(a + "->" + b for a, b in zip(left, right, strict=True))
        transitions[mode] = pairs
    return dict(format="paired-order-v1", traces=stats, transitions=transitions)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, nargs=3, metavar=("ORIGINAL", "REORDERED", "OUTPUT"))
    args = parser.parse_args()
    if args.capture:
        capture(*args.capture)
    else:
        print(json.dumps(compare(trial.HERE / "trace.json.gz", trial.HERE), indent=2, sort_keys=True))
