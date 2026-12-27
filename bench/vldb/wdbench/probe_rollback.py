#!/usr/bin/env python3
"""Require late CRJ memory refusal, full SPARQL fallback and same-worker recovery."""
import argparse
from collections import Counter
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paired_subset
from dispatch import RESERVES, batches
from plateau.ledger import Q
from plateau.oracle import Case, replay
from probe_plateau import answer, graph, jena, require
from worker import worker_env

SIDE = 112
ROUNDS = SIDE * SIDE + 3 * SIDE + 1
LOW, HIGH = 1, 64
PREFIX = ((5, 11), (30, 16), (40, 7), (20, 8), (4, 9))
LATE = (30, 9)


def triples():
    yield from graph()
    # Disjoint forward and reverse components. Each root reaches 2*SIDE vertices.
    for i in range(SIDE):
        yield f"<urn:n70> <urn:p> <urn:n{1000+i}> .\n"
        yield f"<urn:n{3000+i}> <urn:p> <urn:n71> .\n"
        for j in range(SIDE):
            yield f"<urn:n{1000+i}> <urn:p> <urn:n{2000+j}> .\n"
            yield f"<urn:n{4000+j}> <urn:p> <urn:n{3000+i}> .\n"


def request(hard, inverse):
    pivot = (70, 71) if hard else (71, 70)
    rows = (*PREFIX, pivot, LATE, PREFIX[-1], LATE, pivot)
    return Case("rollback", tuple(row[::-1] if inverse else row for row in rows), inverse)


def expected(case):
    # Both pivots are negative. The final unseen positive demand occurs twice.
    return Counter(tuple(f"urn:n{x:02}" for x in case.pairs[i]) for i in (0, 4, 6, 7, 8))


def cases():
    for inverse in (False, True):
        for hard in (False, True):
            case = request(hard, inverse)
            yield "pressure" if hard else "control", inverse, case.request().encode(), expected(case)


def control(strategy, inverse, prefix):
    # The cheap pivot has two empty lists. Its first six demands already
    # open all roots. Cutting the suffix therefore preserves the clock.
    case = request(False, inverse)
    if prefix:
        case = Case(case.name, case.pairs[:6], inverse)
    price, proof = strategy.split("-")
    if price == "concave":
        # Six-root cumulative clock reference, identical in both orientations.
        fields = "rounds events edges reused reused_edges".split()
        if prefix:
            values = (50, 62, 36, 21, 14) if proof == "paired" else (36, 48, 29, 13, 10)
        else:
            fields += "ties free_rounds bid_cells bid_steps bid_activations bid_ticks".split()
            values = ((61, 73, 42, 29, 17, 12, 0, 45, 64, 1, 1843099) if proof == "paired" else
                      (41, 53, 33, 18, 14, 12, 0, 37, 42, 1, 1404610))
        return dict(zip(fields, values, strict=True))
    result = replay(case, price, proof == "meeting")
    total = result["total"]
    fresh_edges = sum(bool(e[5]) and bool(e[9]) for e in result["events"])
    return dict(total, reused=total["events"] - total["items"], reused_edges=total["edges"] - fresh_edges)


def edges(copies):
    span = min(copies, (SIDE + 1)**2)
    return span - span // (SIDE + 1)


def check_batch(b, strategy, cap, hard, inverse):
    require(all(type(b.get(k)) is int for k in ("input_bytes", "scratch_bytes", "peak_bytes")),
            "missing allocation counters")
    refused = hard and cap == LOW
    expected = dict(strategy=strategy, predicate_known=True, trace_omitted=False, plus=True, inverse=inverse,
                    rows=10, pairs=7, sources=6, targets=6, counts=0, eligible=True, fallback=refused,
                    pruned_edges=0, gap_hits=0, walk_hits=0,
                    reason="capacity" if refused else "eligible")
    c = control(strategy, inverse, refused)
    if refused:
        # Remove the cheap pivot's two END replies. A final half-tie
        # can fail during the first discovery before the other reply.
        d = b["events"] - (c["events"] - 2)
        require(2 * (SIDE + 1) <= d < 2 * ROUNDS, "refusal outside the sixth demand")
        expected.update(rounds=c["rounds"] - 1 + (d + 1)//2, events=c["events"] - 2 + d,
                        edges=c["edges"] + edges(d//2) + edges((d+1)//2),
                        reused=c["reused"], reused_edges=c["reused_edges"], replay_ns=0)
    else:
        # One empty tie becomes ROUNDS fresh ties. No activation or
        # shared delivery is possible in either pressure component.
        extra = ROUNDS - 1 if hard else 0
        expected.update(c)
        for key in ("rounds", "ties", "bid_steps"):
            expected[key] += extra
        for key in ("events", "bid_cells"):
            expected[key] += 2 * extra
        expected["edges"] += 2 * edges(extra)
        expected["bid_ticks"] += Q * extra
        require((b["peak_bytes"] > LOW << 20) == hard, "missing pressure control")
        require(0 < b["bid_bytes"] <= b["scratch_bytes"], "missing clock reservation")
        expected["bid_bytes"] = b["bid_bytes"]
    expected["items"] = expected["seeks"] = expected["events"] - expected["reused"]
    expected["edge_items"] = expected["edges"] - expected["reused_edges"]
    require(0 < b["input_bytes"] < b["peak_bytes"] == b["input_bytes"] + b["scratch_bytes"] <= cap << 20,
            "invalid memory receipt")
    variable = {"v", "input_bytes", "scratch_bytes", "peak_bytes", "scheduler_ns", "probe_ns",
                "filter_ns", "group_ns", "replay_ns"}
    require(b.keys() <= expected.keys() | variable, "mixed clock evidence")
    for key, value in expected.items():
        require(type(b.get(key)) is type(value) and b[key] == value, f"incorrect {key}")
    return {k: v for k, v in b.items() if not k.endswith("_ns")}


def exercise(base, size, mode, binary, strategy, cap, seen):
    argv = [str(base)] * 3 + ["--case-list", "bindings", "--" + mode, str(binary), "--crj", strategy,
                             "--cache-mb", "64", "--memory-mb", str(cap), "--max-rows", "100", "--max-bytes", "65536"]
    args = paired_subset.parser().parse_args(argv)
    args.anchor = args.cgroup = None
    args.trace_plan = True
    args.expected_triples = size
    with paired_subset.connect(mode, binary, args) as (worker, capture):
        worker.start()
        for inverse in (False, True):
            for hard in ((False, True, False) if cap == LOW else (False, True)):
                print(mode, strategy, cap, int(inverse), int(hard), end=" ", flush=True)
                case = request(hard, inverse)
                bag = expected(case)
                capture.begin()
                start = args.dispatch_path.stat().st_size
                record, payload = worker.ask(case.request().encode())
                trace = capture.finish("baseline", strategy)
                require(record["status"] == "ok" and type(record["start"]) is int and record["start"] == 1
                        and not record.get("aborted"), "failed or restarted worker")
                if mode == "ids":
                    require(type(record.get("id_rows")) is int and record["id_rows"] == sum(bag.values()),
                            "wrong ID cardinality")
                else:
                    require("id_rows" not in record, "mixed worker protocols")
                require(answer(payload) == bag, "incomplete typed bag")
                require(trace["error"] is None and len(trace["batches"]) == 1, "expected one dispatch")
                with args.dispatch_path.open("rb") as stream:
                    stream.seek(start)
                    batch, = batches(stream, strategy)
                require(trace["batches"][0].items() <= batch.items(), "mixed dispatch evidence")
                receipt = check_batch(batch, strategy, cap, hard, inverse)
                key = (strategy, inverse, cap if hard else None)
                require(seen.setdefault(key, receipt) == receipt, "recovery, cap or API disagreement")
                print(receipt["reason"], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("triplelight", type=Path)
    parser.add_argument("ids", type=Path)
    parser.add_argument("--jena-classpath", help="also verify generated answers with Apache Jena ARQ")
    args = parser.parse_args()
    names = {f"{p}-{proof}" for p in ("concave", "saturated", "plateau4", "plateau2")
             for proof in ("paired", "meeting")}
    require(set(RESERVES) == names and len(RESERVES) == 8, "expected eight reserve policies")
    with TemporaryDirectory(prefix="crj-rollback-") as tmp:
        source, base = Path(tmp) / "graph.nt", Path(tmp) / "base"
        data = list(triples())
        source.write_text("".join(data), encoding="ascii")
        if args.jena_classpath:
            jena(args.jena_classpath, source, cases())
        subprocess.run([args.triplelight.resolve(), "build-disk", source, base], check=True,
                       env=worker_env(argparse.Namespace(isolate_policies=True)))
        seen = {}
        for api, binary in (("ids", args.ids), ("http", args.triplelight)):
            for strategy in RESERVES:
                for cap in (HIGH, LOW):
                    exercise(base, len(data), api, binary.resolve(), strategy, cap, seen)


if __name__ == "__main__":
    main()
