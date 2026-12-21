"""Audit sparse native one-round matching probes and future contact reservations."""
import argparse
from collections import Counter
import json
from pathlib import Path

from ..oracle.cut import minimum
from .rectangle_checks import _staircase
from .traces import _covers, _expect, validate
from .walks import term, verdict


STRATEGIES = ("probe", "probe-reverse", "reserve", "reserve-reverse")


def _matching(stream, active, size):
    if len(stream) < 2 * size:
        raise ValueError("short matching prelude")
    prefix = [(term(stream[i][1]), term(stream[i][2])) for i in range(0, 2 * size, 2)]
    selected = set(prefix)
    if (len({s for s, _ in prefix}) != size or len({t for _, t in prefix}) != size
            or prefix != [p for p in active if p in selected]):
        raise ValueError("matching prelude is not stable and maximum")
    return prefix


class _Replay:
    def __init__(self, graph, inverse, reverse):
        self.graph = graph
        self.inverse = inverse
        self.row = int(reverse)
        self.anchor = 1 - self.row
        self._position = Counter()
        self._reservations = set()
        self.groups = []
        self.events = []
        self.rounds = 0
        self.extras = 0
        self.reserved = 0
        self.redeemed = 0

    def _paths(self, pair):
        return self.graph.paths(*pair, self.inverse)

    def _depths(self, pair):
        return tuple(self._position[side, root] for side, root in enumerate(pair))

    def _answer(self, pair):
        return verdict(*self._paths(pair), *self._depths(pair), True)

    def _advance(self, pair, side):
        path = self._paths(pair)[side]
        key = side, pair[side]
        position = self._position[key]
        if path.done(position):
            raise ValueError("advance after exhaustion")
        _, item = path.events[position]
        self._position[key] += 1
        self.events.append([self.rounds, *pair, "fr"[side], pair[side], position + 1, item,
                            path.done(position + 1)])
        contact = pair[side], item
        if side == self.anchor and contact in self._reservations:
            self._reservations.remove(contact)
            self.redeemed += 1
            return True
        return False

    def match(self, pair):
        self.rounds += 1
        self._advance(pair, self.row)
        self._advance(pair, self.anchor)
        self.groups.append((pair, self._depths(pair)))

    def extra(self, pair):
        if self._answer(pair) is not None:
            return
        self.rounds += 1
        self.extras += 1
        self._advance(pair, self.row)
        result = self._answer(pair)
        if result is not None and result[1]:
            self.reserved += 1
            self._reservations.add((pair[self.anchor], pair[self.row]))
            lengths = list(self._depths(pair))
            # Used only by the offline packing verifier. The online rule
            # stores the absent endpoint ID, never a discovery position.
            lengths[self.anchor] = self._paths(pair)[self.anchor].arrival[pair[self.row]]
        else:
            while self._advance(pair, self.anchor):
                self.rounds += 1
            lengths = self._depths(pair)
        self.groups.append((pair, lengths))

    def resolve(self, pair):
        while (answer := self._answer(pair)) is None:
            self.rounds += 1
            if not self._advance(pair, self.anchor):
                self._advance(pair, self.row)
                self.groups.append((pair, self._depths(pair)))
        return [self.rounds, *pair, *answer]

    def packing(self, certs):
        """Validate token disjointness and necessity even for unconsumed promises."""
        occupied = set()
        for pair, (x, y) in self.groups:
            if x == 0 or y == 0 or certs[pair].decided(x - 1, y - 1):
                raise ArithmeticError("offline prefixes can avoid both assigned tokens")
            occupied.add(("f", pair[0], x))
            occupied.add(("r", pair[1], y))
        paid = {(role, root, level) for _, _, _, role, root, level, _, _ in self.events}
        if (len(occupied) != 2 * len(self.groups) or len(paid) != len(self.events)
                or not paid <= occupied or len(occupied - paid) != self.reserved - self.redeemed):
            raise ArithmeticError("missing or reused packing token")
        return len(self.groups)


def check(graph, batch, trace, strategy, log):
    if strategy not in STRATEGIES:
        raise ValueError("unknown probe strategy")
    plus, inverse = batch["plus"], batch["inverse"]
    if type(plus) is not bool or type(inverse) is not bool:
        raise ValueError("invalid path flags")
    pairs = list(dict.fromkeys((term(s), term(t)) for s, t in batch["pairs"]))
    free, active = [], []
    for s, t in pairs:
        value = graph.free(s, t, plus)
        if value is None:
            active.append((s, t))
        else:
            free.append([s, t, value])
    maximum = sum(map(len, _covers(active, False)))
    matching = _matching(trace["events"], active, maximum)
    job = _Replay(graph, inverse, strategy.endswith("-reverse"))
    for pair in matching:
        job.match(pair)
    if strategy.startswith("reserve"):
        covered = {pair[job.row] for pair in matching}
        for pair in active:
            if pair[job.row] not in covered:
                covered.add(pair[job.row])
                job.extra(pair)
    decisions = [[0, s, t, "zero", value] for s, t, value in free]
    decisions.extend(job.resolve(pair) for pair in active)
    expected = dict(v=1, strategy=strategy, plus=plus, inverse=inverse, predicate_known=graph.known,
                    pairs=[d[1:3] for d in decisions], zero=free, events=job.events, decisions=decisions)
    for field, value in expected.items():
        _expect(value, trace[field], field)
    closure = graph.closure({s for s, _ in pairs}, plus, inverse)
    if any(result != (t in closure[s]) for _, s, t, _, result in decisions):
        raise ArithmeticError("wrong closure result")
    certs = {p: _staircase(graph, set(), *p, plus, inverse, "meeting") for p in pairs}
    opt, packing = minimum(certs).cost, job.packing(certs)
    if not packing <= opt <= len(job.events) <= 2 * packing:
        raise ArithmeticError("static dual and event cost do not agree")
    fields = dict(strategy=strategy, rounds=job.rounds, events=len(job.events), matched_pairs=maximum,
                  extra_probes=job.extras, reserved=job.reserved, redeemed=job.redeemed)
    for name, value in fields.items():
        _expect(value, log[name], "dispatch " + name)
    return dict(**fields, pairs=len(pairs), zero=len(free), optimum=opt, packing=packing,
                input_rows=len(batch["pairs"]), matches=sum(t in closure[s] for s, t in batch["pairs"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("private", type=Path)
    result = validate(parser.parse_args().private, strategies=STRATEGIES, checker=check)
    print(json.dumps(result, sort_keys=True, indent=2))
