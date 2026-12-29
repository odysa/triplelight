"""Select an archived support index from an integer slot or an explicit deterministic bit tape."""

import argparse
from bisect import bisect_right
from itertools import accumulate
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent


def split(weights):
    if not weights or not all(type(w) is int and w > 0 for w in weights):
        raise ValueError("positive integer masses required")
    edges = list(accumulate(weights))
    return edges.pop(), edges


def slot(weights, index):
    d, edges = split(weights)
    if type(index) is not int or not 0 <= index < d:
        raise ValueError("slot outside support")
    return bisect_right(edges, index)


class Stepper:
    __slots__ = ("choice",)

    def step(self, bit):
        if self.choice is not None:
            raise ValueError("draw already completed")
        if type(bit) is not int or bit not in (0, 1):
            raise ValueError("expected one integer bit")
        self._advance(bit)


class Rejection(Stepper):
    """Read a whole proposal before rejecting any of its bits."""

    __slots__ = ("d", "edges", "k", "remaining", "x")

    def __init__(self, weights):
        self.d, self.edges = split(weights)
        self.k = self.remaining = (self.d - 1).bit_length()
        self.x = 0
        self.choice = None if self.k else 0

    def _advance(self, bit):
        self.x = 2 * self.x + bit
        self.remaining -= 1
        if not self.remaining:
            if self.x < self.d:
                self.choice = bisect_right(self.edges, self.x)
            else:
                self.x = 0
                self.remaining = self.k


class Interval(Stepper):
    """Keep only boundaries strictly inside the current half-open input interval."""

    __slots__ = ("d", "edges", "left")

    def __init__(self, weights):
        self.d, self.edges = split(weights)
        self.left = 0
        self.choice = None if self.edges else 0

    def _advance(self, bit):
        shift = self.d if bit else 0
        kept = 0
        for remainder in self.edges:
            new = 2 * remainder - shift
            if new <= 0:
                self.left += 1
            elif new < self.d:
                self.edges[kept] = new
                kept += 1
        del self.edges[kept:]
        if not kept:
            self.choice = self.left


class Tree(Stepper):
    """Knuth–Yao probability digits via integer long division, one column at a time."""

    __slots__ = ("d", "remainders", "rank")

    def __init__(self, weights):
        self.d, _ = split(weights)
        self.remainders = list(weights)
        self.rank = 0
        self.choice = None if len(weights) > 1 else 0

    def _advance(self, bit):
        child = 2 * self.rank + bit
        for i, old in enumerate(self.remainders):
            new = 2 * old
            if new >= self.d:
                new -= self.d
                if not child:
                    self.choice = i
                    return
                child -= 1
            self.remainders[i] = new
        self.rank = child


ALGORITHMS = {"interval": Interval, "tree": Tree, "rejection": Rejection}


def feed(state, bits):
    """Return the bits consumed. A pending state can resume with a later chunk."""
    if type(bits) is not str or any(b not in "01" for b in bits):
        raise ValueError("expected a binary string")
    used = 0
    while used < len(bits) and state.choice is None:
        state.step(int(bits[used]))
        used += 1
    return used


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", help="for example c2rpqs/143")
    parser.add_argument("model", choices=("meeting", "paired"))
    data = parser.add_mutually_exclusive_group(required=True)
    data.add_argument("--slot", type=int)
    data.add_argument("--bits", help="finite 0/1 prefix, most significant bit first")
    parser.add_argument("--method", choices=ALGORITHMS)
    parser.add_argument("--order", help="interval only, permutation of original indices, e.g. 102")
    args = parser.parse_args()
    rows = json.loads((HERE / "laws.json").read_bytes())
    matches = [g for g in rows if (g["batch"], g["model"]) == (args.batch, args.model)]
    if len(matches) != 1:
        parser.error("unknown batch and model")
    game, = matches
    masses = [s["weight"] for s in game["support"]]
    order = tuple(range(len(masses)))
    if args.order is not None:
        if args.slot is not None or args.method not in (None, "interval"):
            parser.error("--order applies only to --bits with the interval method")
        if sorted(args.order) != [str(i) for i in order]:
            parser.error("invalid permutation")
        order = tuple(map(int, args.order))
        masses = [masses[i] for i in order]
    try:
        if args.slot is not None:
            if args.method is not None:
                parser.error("choose --method with --bits")
            result = slot(masses, args.slot)
            out = dict(slot=args.slot)
        else:
            method = args.method or "interval"
            state = ALGORITHMS[method](masses)
            consumed = feed(state, args.bits)
            result = None if state.choice is None else order[state.choice]
            out = dict(method=method, bits_consumed=consumed)
            if args.order is not None:
                out["order"] = args.order
    except ValueError as error:
        parser.error(str(error))
    out.update(support_index=result, pending=result is None,
               plan_commitment=None if result is None else game["support"][result]["plan"])
    print(json.dumps(out, sort_keys=True))


if __name__ == "__main__":
    main()
