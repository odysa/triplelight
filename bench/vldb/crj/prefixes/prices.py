"""Reprice the unchanged paired/meeting schedule against pinned historical cuts."""

import argparse
from collections import Counter, deque
from fractions import Fraction
import json
from pathlib import Path

from ...wdbench.prepare import digest
from . import subset
from .capture import LARGE, POLICIES, REFERENCE
from .measure import demand_identity
from .report import check, natural

# These are the two public cuts pinned in corpus_v3_offline. The mixed
# objective charges one per delivery and alpha for each distinct cell.
CUTS = REFERENCE.parents[1] / "crj-posting-oracle"
PINS = {
    "wdbench.jsonl": "9f8e6f8106298eff3478afd84b2fcbcff940c3729db6f69f8f48eae8c13e6be1",
    "mixed/wdbench.jsonl": "0921af07e9029f76b180fedc864b95546d0957b652b5b4e2140260640165fdbf",
}
PRICES = {"events": (0, 1), "cells": (1, 0), "events+cells": (1, 1),
          "events+4*cells": (4, 1), "events+16*cells": (16, 1)}
SHAPE = ("rows", "sources", "targets", "pairs", "trace_sha256", "demand_sha256")
METERS = ("events", "rounds", "edges", "items", "edge_items", "reused", "reused_edges")


def score(paid, optimum):
    check(natural(optimum) and 0 < optimum <= paid, "invalid historical price")
    return dict(paid=paid, historical_opt=optimum, ratio=str(Fraction(paid, optimum)))


def join(old, row, price):
    """Check each cut against the *same* case, schedule and certificate model."""
    check(row["model"] == old["strategy"] and row["id"] == old["id"]
          and all(row[k] == old[k] for k in SHAPE) and row["positive"] == old["bound"]["positive"]
          and row["prefix_opt"] == old["bound"]["lower"], "different posting evidence")
    cut, memo = row["bound"], row["memo"]
    check(cut["exact"] is True and cut["lower"] == cut["upper"] and cut["stopped"] == "exact",
          "open posting cut")
    check(all(natural(memo[k]) for k in METERS) and all(memo[k] == old[k] for k in ("events", "rounds", "edges"))
          and memo["events"] == memo["items"] + memo["reused"]
          and memo["edges"] == memo["edge_items"] + memo["reused_edges"], "changed memo schedule")
    alpha, beta = PRICES[price]
    bill = score(alpha * memo["items"] + beta * memo["events"], cut["lower"])
    check(all(bill[k] == memo[k] for k in ("paid", "ratio")), "wrong posting price")
    return bill, {k: memo[k] for k in METERS}


def catalog():
    # Query identity is essential. Cases 125 and 132 have identical tapes
    # within each arm but different input multiplicities and answer bags.
    old = {(arm, key): r for arm in POLICIES for key, r in subset.certified(arm).items()}
    result = {k: dict(prices={"events": score(r["events"], r["bound"]["lower"])},
                      **{name: r[name] for name in (*SHAPE, "id")}) for k, r in old.items()}
    for name, pin in PINS.items():
        raw = (CUTS / name).read_bytes()
        check(digest(raw) == pin, "changed posting cuts")
        for line in raw.splitlines():
            row = json.loads(line, object_pairs_hook=subset.unique)
            key = row["model"], row["id"]
            entry = result[key]
            weights = (row["alpha"], row["beta"]) if name.startswith("mixed/") else (1, 0)
            price, = [p for p, w in PRICES.items() if w == weights]
            check(price not in entry["prices"], "duplicate posting cut")
            bill, meters = join(old[key], row, price)
            check(entry.setdefault("memo", meters) == meters, "different cell counts across prices")
            entry["prices"][price] = bill
    for key, entry in result.items():
        check(entry["prices"].keys() == PRICES.keys(), "missing posting cut")
        if key[0] == "meeting":
            other = result["paired", key[1]]
            check(all(entry["prices"][p]["historical_opt"] <= other["prices"][p]["historical_opt"]
                      for p in PRICES), "meeting optimum increased")
    return result


def totals(entries):
    """Sum independent requests. Identical cells never carry across requests."""
    if not entries:
        return dict(requests=0, prices=None, worst_common_price_ratio=None)
    prices = {
        p: score(sum(e["prices"][p]["paid"] for e in entries),
                 sum(e["prices"][p]["historical_opt"] for e in entries))
        for p in PRICES
    }
    # Every feasible mixed purchase costs at least the weighted sum of
    # the two pure optima. Both axes themselves are allowed prices.
    worst = max(Fraction(prices[p]["ratio"]) for p in ("events", "cells"))
    check(all(Fraction(v["ratio"]) <= worst for v in prices.values()), "mixed price outside endpoint bound")
    return dict(requests=len(entries), prices=prices, worst_common_price_ratio=str(worst))


def historical():
    cuts = catalog()

    def panel(exclude=None):
        return {arm: totals([v for (a, k), v in cuts.items() if a == arm and k != exclude]) for arm in POLICIES}

    return dict(source="historical_receipts_only", private_bytes_checked=False, strategies=panel(),
                sensitivity_excluding_143=panel(LARGE))


def recount(events):
    """Reconstruct the width-one keys of a previously matched v1 tape.

    The first occurrence of a vertex enqueues it once. A list end retires
    the head and resets the resume token even for an empty posting. Thus
    each root's queue and previous neighbor are determined by its prefix.
    """
    cursors, cells = {}, {}
    edges = 0
    for i, (round_id, s, t, role, root, rank, value, done) in enumerate(events):
        check(round_id == 1 + i // 2 and role == "fr"[i % 2] and root == (s, t)[i % 2],
              "incorrect paired step")
        if i % 2:
            check(events[i - 1][1:3] == [s, t], "changed demand within a round")
        key = role, root
        if key not in cursors:
            cursors[key] = deque([root]), {root}, None, 0
        queue, seen, previous, length = cursors[key]
        check(queue and rank == length + 1, "discontinuous prefix")
        cell = role, queue[0], previous
        check(cells.setdefault(cell, value) == value, "conflicting posting value")
        if value is None:
            queue.popleft()
        else:
            edges += 1
            check(previous is None or previous < value, "posting out of order")
            if value not in seen:
                seen.add(value)
                queue.append(value)
        check(done is (not queue), "inconsistent exhaustion")
        cursors[key] = queue, seen, value, rank
    check(len(events) % 2 == 0, "incomplete paired round")
    edge_items = sum(v is not None for v in cells.values())
    return dict(events=len(events), edges=edges, rounds=len(events) // 2, items=len(cells), edge_items=edge_items,
                reused=len(events) - len(cells), reused_edges=edges - edge_items)


def replay(stream, item, request, arm, entry):
    check(request["id"] == entry["id"] and all(request[k] == entry[k] for k in SHAPE)
          and request["opt"] == entry["prices"]["events"]["historical_opt"], "wrong request or prefix price")
    check(item["records"] == 1 and 0 < item["bytes"] <= 128 << 20, "expected one bounded record")
    stream.seek(item["offset"])
    raw = stream.read(item["bytes"])
    check(len(raw) == item["bytes"] and raw.endswith(b"\n") and raw.count(b"\n") == 1
          and digest(raw) == item["sha256"] == entry["trace_sha256"], "different event bytes")
    trace = json.loads(raw, object_pairs_hook=subset.unique)
    del raw
    check(trace["v"] == 1 and trace["strategy"] == arm and demand_identity(trace) == entry["demand_sha256"],
          "different ordered demand or policy")
    check(recount(trace["events"]) == entry["memo"], "different posting replay")


def audit(folder, stream):
    """Retain all W2 dispositions. Only price exact matches with checked private bytes."""
    check(stream is not None, "private tape required")
    result = subset.audit(folder, stream)
    check(result["panel"] == "crj" and result["private_bytes_checked"], "expected private CRJ evidence")
    _, samples = subset.load(folder)
    cuts = catalog()
    matched, verified = [], []
    for request, sample in zip(result["requests"], samples, strict=True):
        check(request["id"] == sample["case"], "changed receipt order")
        request["dispatch_reasons"] = Counter(b["reason"] for b in sample["trace"]["batches"])
        request["counterfactual"] = None
        if request["evidence"] != "identical_transcript":
            continue
        arm = result["strategy"]
        entry = cuts[arm, request["id"]]
        replay(stream, sample["crj_tape"], request, arm, entry)
        request["counterfactual"] = dict(memo=entry["memo"], prices=entry["prices"])
        matched.append(entry)
        if request["status"] == "ok":
            verified.append(entry)
    result["counterfactual"] = dict(
        source="historical_cuts_and_private_recount",
        full_panel=totals(matched) if len(matched) == len(samples) else None,
        matched=totals(matched), matched_with_verified_answer=totals(verified),
    )
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="mode", required=True)
    modes.add_parser("history")
    current = modes.add_parser("check")
    current.add_argument("folder", type=Path)
    current.add_argument("--private", required=True, type=Path)
    args = cli.parse_args()
    if args.mode == "history":
        report = historical()
    else:
        with args.private.open("rb") as tape:
            report = audit(args.folder, tape)
    print(json.dumps(report, indent=2))
