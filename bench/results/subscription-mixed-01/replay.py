"""Read the sibling archives, reprice every case and verify the mixed certificate."""

import argparse
import json
import sys
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRICES = HERE.parent / "subscription-prices-01"
INPUT = HERE.parent / "repeated-subscriptions-01"


def read(name):
    return json.loads((HERE / name).read_bytes())


def load():
    if not __debug__:
        raise RuntimeError("assertions required")
    for name, expected in read("inputs.json").items():
        if sha256((HERE.parent / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"input digest mismatch for {name}")
    sys.path[:0] = [str(HERE), str(PRICES), str(INPUT)]


def packets():
    from study import after
    from study import read as lines
    from subscriptions import rosters

    prices = lines(PRICES / "witnesses/prices.jsonl")
    archive = (PRICES / "witnesses/mixtures.jsonl").read_bytes().splitlines()
    mixtures = dict(map(json.loads, archive))
    assert sorted(mixtures) == [20, 21, 22, 23, 26, 27, 28, 29]
    assert len(archive) == len(mixtures)
    carry, reset = (lines(INPUT / f"{key}.jsonl") for key in ("carry", "reset"))
    for (i, p), roster, rates, keep, old in zip(
        after(), rosters(INPUT), prices, carry, reset, strict=True
    ):
        # The two earlier packets expand the same subscription independently.
        actual = [tuple(p.items[j][1] for j in group) for group in p.batches]
        assert roster.demand() * 2 == actual and p.slots == 64
        keep = keep["keep"]
        assert all(p.items[p.after[j]][0] < p.switch for j in old["keep"])
        twice = old["keep"] + [s + len(p.items) // 2 for s in old["keep"]]
        paths = []
        for q, ids in mixtures.get(i, [["1", keep]]):
            assert ids == sorted(set(ids)) and Fraction(q) > 0
            assert all(type(j) is int for j in ids)
            paths.append((Fraction(q), set(ids)))
        yield (
            i,
            p,
            p.prices(rates),
            paths,
            p.primal(keep)["cost"],
            p.primal(twice)["cost"],
        )


def ceiling_on_prices(p, z, paths, value):
    from pricing import trajectory

    assert sum(q for q, _ in paths) == 1
    loads = [0] * len(z)
    total = 0
    for q, ids in paths:
        bill, live = trajectory(p, ids)
        assert (
            8 * bill + sum((x - p.slots) * t for x, t in zip(live, z, strict=True))
            == value
        )
        total += q * bill
        loads = [s + q * x for s, x in zip(loads, live, strict=True)]
    assert 8 * total == value and max(loads) <= p.slots
    assert all(x == p.slots for x, t in zip(loads, z, strict=True) if t)


def compute(search=False):
    from direct import project

    from pricing import evaluate, trials
    from roster29 import FIRST, SECOND, alternate, certificates, couplings, price_for
    from separate import scan

    data = read("witnesses.json")
    directions = data["directions"]
    assert set(directions) == {"20", "21", "23", "26", "27", "28", "29"}
    assert directions["29"] == price_for(FIRST)
    lower, checked = [], {}
    stored = {side: Counter() for side in ("incoming", "outgoing", "single")}
    totals = Counter()
    attempts, locality = {}, {}
    for i, p, z, paths, primal, reset in packets():
        value = project(p, z, {}, [])[0]  # no signed exclusions
        ceiling_on_prices(p, z, paths, value)
        one = joint = value
        if len(paths) > 1:
            assert not p.rows and p.h == 2
            for side in stored:
                stored[side].update(scan(p, paths, side))
            if search:
                from rediscover import discover

                checked[i] = discover(p, z, paths, value)
        if str(i) in directions:
            direction = directions[str(i)]
            assert evaluate(p, z, direction, 0)[0] == value
            ledger = trials(p, z, direction)
            attempts[str(i)] = ledger
            joint = ledger[str(direction["step"])]["eighths"]
            assert (
                value
                < joint
                == max(entry.get("eighths", 0) for entry in ledger.values())
            )
            if i != 29:
                assert all(len(cuts) == 1 for _, cuts, _ in direction["rows"])
                one = joint
        both = joint
        if i == 29:
            x, y = alternate(paths, data["toggle_29"])
            locality = couplings(p, z, x, y, data["changes_29"])
            other = [(Fraction(1, 2), x), (Fraction(1, 2), y)]
            for side in ("incoming", "outgoing"):
                point = scan(p, other, side, locality["impossible"])
                assert (
                    point["pairs"] == 51040 and point["one"] == 0 and point["two"] == 8
                )
                locality[side] = point["detected"]
            assert locality["incoming"] == locality["outgoing"]
            certs = certificates(p, z, x, y, locality["incoming"])
            assert certs["first"]["trials"] == attempts["29"]
            locality["certificates"] = certs
            both = certs["both"]["controls_eighths"]["joint"]
            assert both == 8 * primal
        assert (joint + 7) // 8 == (both + 7) // 8 == primal <= reset
        lower.append([i, value, one, joint, both, primal, reset])
        totals.update(primal=primal, reset=reset, gaps=len(z))
        for name, score in (
            ("ordinary", value),
            ("one", one),
            ("joint", joint),
            ("both", both),
        ):
            totals[f"{name}_eighths"] += score
            totals[f"{name}_ceilings"] += (score + 7) // 8
    assert len(lower) == 40
    assert [totals[f"{k}_ceilings"] for k in ("ordinary", "one", "joint", "both")] == [
        41047,
        41050,
        41051,
        41051,
    ]
    if search:
        rediscovered = {
            str(i): row for i, (row, _, _) in checked.items() if row is not None
        }
        assert rediscovered == directions | {"29": price_for(FIRST, SECOND)}
        assert checked[29][1:] == (data["toggle_29"], data["changes_29"])
    return dict(
        totals=dict(totals),
        roster29=locality,
        released_scan=stored,
        trials=attempts,
        row_fields=[
            "index",
            "ordinary_eighths",
            "one_eighths",
            "joint_eighths",
            "both_eighths",
            "primal",
            "reset",
        ],
        rows=lower,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--search", action="store_true", help="also regenerate the directions"
    )
    args = parser.parse_args()
    load()
    report = compute(args.search)
    if (json.dumps(report, sort_keys=True, indent=2) + "\n").encode() != (
        HERE / "report.json"
    ).read_bytes():
        raise ValueError("report mismatch")
    from negatives import check

    check(packets(), read("witnesses.json"))
    print("Verified 40 rosters, local couplings, finite prices and negative controls.")
    print("Summed individual ceilings 41047 -> 41050 -> 41051 -> 41051")
    print("Roster 29 exact bounds 1949 -> 1949.5 -> 1950")
    if args.search:
        print(
            "Reconstructed the price directions, alternate histories and all upper witnesses."
        )


if __name__ == "__main__":
    main()
