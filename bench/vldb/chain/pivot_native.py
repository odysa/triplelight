"""Replay matrix choices and all source, queue, probe and allocation bills."""

import gzip
import json
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

from . import native
from .model import require
from .paid import guarded
from .paid_native import predict
from .paid_plan import PUBLIC as PAID
from .pivot import geometry
from .pivot_plan import PUBLIC, registration, roster
from .protocol import digest, show

SOURCE = "3e215c1f8b74ef31e087dd2332b97bf040964d77"
ARMS = ("PaidFifo", "PaidHeads", "PaidReturns", "PaidPivots")


def entries():
    return "".join(native.line(world) for _, world in roster()).encode("ascii")


def sparse(wide, state, g, arm):
    fee = 0
    choice = None
    bill = wide["alias_work"]
    if state.close:
        if arm == "PaidPivots":
            choice, fee = g.pick()
        else:
            choice = {"PaidHeads": "heads", "PaidReturns": "returns"}[arm]
        matrix = g.heads if choice == "heads" else g.returns
        bill = 3 * len(state.sent) + len(state.queue) + matrix
    row = wide.copy()
    row.update(
        work=wide["work"] + bill - wide["alias_work"] + fee,
        alias_work=bill,
        price_work=fee,
        head_matrices=int(choice == "heads"),
        return_matrices=int(choice == "returns"),
    )
    return row


def trial(records, case, world):
    graph, seeds, _ = world
    state, traces = guarded(graph, seeds)
    g = geometry(graph, seeds, state)
    selected = 2 if state.close else 0
    trace = traces[selected]
    pure = native.counters(world, selected, trace)
    wide = predict(graph, seeds, state, [pure] * 3)
    rows = [wide, *(sparse(wide, state, g, arm) for arm in ARMS[1:])]
    for arm, row in zip(ARMS, rows, strict=True):
        native.check(records, case, arm, row, trace)
    _, heads, returns, best = rows
    require(best["work"] <= wide["work"], "priced overrun")
    require(best["work"] == min(heads["work"], returns["work"]) + best["price_work"], "wrong chooser")
    return rows


def compare(record, rows):
    wide, heads, returns, best = rows
    prices = [r["work"] for r in rows]
    record.update(
        graphs=1,
        live=best["closed_choices"],
        skip=best["raw_choices"],
        seeks=best["seeks"],
        heads_picked=best["head_matrices"],
        returns_picked=best["return_matrices"],
        counted=int(best["price_work"] > 1),
        price=best["price_work"],
        source_tests=best["seed_tests"],
        unpriced=min(prices[1:3]),
        worse_than_both=int(prices[3] > max(prices[1:3])),
    )
    for name, row in zip(ARMS, rows, strict=True):
        record[f"{name}_work"] += row["work"]
        record[f"{name}_aliases"] += row["alias_work"]
    for name, row in zip(ARMS[:3], (wide, heads, returns), strict=True):
        delta = best["work"] - row["work"]
        side = "lower" if delta < 0 else "higher" if delta > 0 else "equal"
        record[f"priced_vs_{name}_{side}"] += 1
        record[f"loss_vs_{name}"] += max(0, delta)
        record[f"max_loss_vs_{name}"] = max(record[f"max_loss_vs_{name}"], delta)


def replay(raw):
    spec = json.loads((PUBLIC / "protocol.json").read_bytes())
    require(spec == registration(), "different roster")
    prior = gzip.decompress((PAID / "native.tsv.gz").read_bytes()).splitlines()[4::5]
    require(raw.splitlines()[: len(prior) * 4 : 4] == prior, "changed earlier control")
    records = iter(raw.decode("ascii").splitlines())
    totals = defaultdict(Counter)
    attempts = 0
    for case, (ticket, world) in enumerate(roster()):
        rows = trial(records, case, world)
        labels = ["all", ticket[0], "activated" if rows[0]["closed_choices"] else "bypassed"]
        if ticket[0] == "prior":
            labels.append(f"prior.{ticket[1]}")
        for label in labels:
            compare(totals[label], rows)
        attempts += len(ARMS)
    require(attempts == 4 * spec["cases"] and next(records, None) is None, "wrong number of attempts")
    return dict(
        source=SOURCE,
        protocol=digest(spec),
        input_sha256=sha256(entries()).hexdigest(),
        raw_sha256=sha256(raw).hexdigest(),
        attempts=attempts,
        complete=attempts,
        earlier_cases=len(prior),
        totals=totals,
    )


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("input", "replay", "derive"))
    parser.add_argument("raw", type=Path, nargs="?")
    args = parser.parse_args()
    if args.command == "input":
        print(entries().decode("ascii"), end="")
        return
    target = PUBLIC / "native.tsv.gz"
    if args.command == "derive":
        if args.raw is None:
            parser.error("expected a raw TSV path")
        raw = args.raw.read_bytes()
        result = replay(raw)
        with target.open("xb") as f:
            f.write(gzip.compress(raw, mtime=0))
    else:
        result = replay(gzip.decompress(target.read_bytes()))
    show(result)


if __name__ == "__main__":
    main()
