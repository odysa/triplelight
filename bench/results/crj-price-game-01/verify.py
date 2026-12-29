"""Check the recorded batch roster and dual and primal arithmetic. Replay both games."""

from argparse import ArgumentParser
import csv
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "crj-price-uncertainty-01")]
from observed import observations, report
from audit_price import axis_check, cost, decode_work, need, sequence, verify
from game import robust
from support import bracket


def replay(row, ledger):
    requested = {}

    def oracle(weights):
        need(weights in ledger, "missing cut")
        return requested.setdefault(weights, ledger[weights])

    for mode in ("endpoints", "concave"):
        result = robust(oracle, row["roots"], all_caps=mode == "concave")
        del result["calls"], result["floors"]
        need(json.loads(json.dumps(result)) == row[mode], "different restricted game")
    need(list(requested) == list(ledger), "cut schedule")


def crosscheck(row, prices, old):
    model, key, roots, cells, events, *rest = prices
    need((row["id"], row["model"]) == (key, model), "different batch or proof mode")
    need((row["trace"], row["demand"]) == (old["trace_sha256"], old["demand_sha256"]), "input hashes")
    need((row["roots"], row["items"], row["events"]) == (roots, cells, events), "old axes")
    need(row["initial"] == old["memo"]["events"], "initial prefix count")
    floors, plans, prices_seen = decode_work(row)
    scalar = verify(row, scalar=True)
    general = verify(row, scalar=False)
    need(scalar == axis_check(row), "independent axis check")
    need(
        rest[3] <= scalar <= rest[4] and scalar <= general and (2 * general - 1) ** 2 <= roots,
        "previous bounds",
    )
    # New plans must respect each of the three archived mixed optima.
    for a, v in zip((1, 4, 16), rest[:3], strict=True):
        w = ((1, a), (roots, 1))
        need(min(a * cost(h, 1) + cost(h, roots) for h in plans) >= v, "old mixed optimum contradicted")
        need(w not in prices_seen or prices_seen[w] == v, "same price, different values")

    ledger = {sequence(c["weights"], roots): sequence(c["curve"], roots) for c in row["cuts"]}
    replay(row, ledger)
    witness = row["concave"]
    lo, hi, q = bracket(witness, floors)
    positions = {k for h, _ in witness["support"] for k, _ in h} | {1, roots}
    return [
        key,
        model,
        cells,
        events,
        roots,
        scalar,
        general,
        f"{float(general):.6f}",
        lo,
        hi,
        q,
        len(floors),
        len(positions - floors.keys()),
        len(ledger),
        sum(len(c["steps"]) for c in row["cuts"]),
        row["extra"],
        row["probes"],
    ]


def results(path):
    root = HERE.parent / "crj-posting-oracle"
    frozen = {(r["id"], r["model"]): r for r in observations(root, "wdbench.jsonl")}
    bounds = {(p[1], p[0]): p for p in report(root)}
    rows = list(map(json.loads, path.read_bytes().splitlines()))
    indexed = {(r["id"], r["model"]): r for r in rows}
    need(
        len(indexed) == len(rows) and indexed.keys() == bounds.keys() == frozen.keys(),
        "duplicate or missing cases",
    )
    table = {k: crosscheck(indexed[k], bounds[k], frozen[k]) for k in sorted(indexed)}
    for model in ("paired", "meeting"):
        left, right = (indexed[f"c2rpqs/{n}", model] for n in (125, 132))
        need(left["demand"] == right["demand"] and left["trace"] == right["trace"], "repeated input")
        need(all(left[k] == right[k] for k in ("endpoints", "concave")), "repeated demand changed")
    return table.values()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, nargs="?", default=HERE / "evidence.jsonl")
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(
        "batch model U E roots scalar all_caps decimal support_lo support_hi denominator caps chord objectives cuts extra probes".split()
    )
    writer.writerows(results(args.data))
