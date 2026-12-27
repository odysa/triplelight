"""Finite oracle for one 18-edge graph. No engine or benchmark worker is used."""

from collections import Counter, defaultdict
from dataclasses import dataclass
import json
from pathlib import Path
import sys

if __package__:
    from .ledger import Ledger
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from ledger import Ledger

EDGES = ((1, 2), (4, 5), (1, 7), (2, 8), (7, 9), (5, 5), (5, 11),
         (5, 12), (13, 14), (5, 14), (1, 5), (4, 16), (16, 7),
         (14, 9), (20, 5), (20, 7), (30, 5), (40, 5))
VERTICES = {v for pair in EDGES for v in pair}
WIDTHS = {"plateau2": 2, "plateau4": 4, "saturated": None}


def closure():
    """Independent path semantics via boolean matrix squaring."""
    reachable = set(EDGES)
    span = 1
    while span < len(VERTICES):
        reachable |= {(u, w) for u, v in reachable for x, w in reachable if x == v}
        span *= 2
    return reachable


POSITIVE = closure()


@dataclass(frozen=True)
class Case:
    name: str
    pairs: tuple
    inverse: bool = False
    star: bool = False

    def truth(self):
        return [p for p in self.pairs if (p[::-1] if self.inverse else p) in POSITIVE
                or self.star and p[0] == p[1] and p[0] in VERTICES]

    def request(self):
        rows = " ".join(f"(:n{a:02} :n{b:02})" for a, b in self.pairs)
        path = ("(^:p)" if self.inverse else ":p") + ("*" if self.star else "+")
        return f"PREFIX : <urn:> SELECT ?s ?t WHERE {{ VALUES (?s ?t) {{ {rows} }} ?s {path} ?t }}"

    def answer(self):
        return {"head": {"vars": ["s", "t"]}, "results": {"bindings": [
            {k: {"type": "uri", "value": f"urn:n{x:02}"} for k, x in zip("st", pair)}
            for pair in self.truth()]}}


def orientations(name, pairs, star=False):
    yield Case(name, tuple(pairs), False, star)
    yield Case(name + "-inverse", tuple((t, s) for s, t in pairs), True, star)


def primary():
    for label, target, other in (("paired", 14, 9), ("meeting", 9, 14)):
        base = [(30, 8), (4, target), (30, target), (4, 8)]
        ext = [(4, other), (40, target)]
        for n, suffix in enumerate(("", "-reuse", "-third")):
            yield from orientations(label + suffix, base + ext[:n] + [base[2]])


def controls():
    # Five live roots consume the same posting, even at width two.
    fan = [(5, 11), (30, 16), (40, 7), (20, 8), (4, 9), (4, 9)]
    yield from orientations("alias-five", fan)
    # A paid head parks and returns after two other copies have delivered.
    yield from orientations("paid-late", [(5, 5), (4, 11), (30, 16), (4, 14)])
    # A free tie has two untouched winners. Star bypasses that tie.
    both = [(30, 11), (40, 12), (5, 5), (5, 5)]
    yield from orientations("tie-plus", both)
    yield from orientations("tie-star", both, True)
    diagonal = [(30, 30), (8, 8), (5, 5), (30, 30)]
    yield from orientations("self-plus", diagonal)
    yield from orientations("self-star", diagonal, True)
    # Extra trivial pairs enter the opening census without buying a posting.
    for label, target, other in (("paired", 14, 9), ("meeting", 9, 14)):
        rows = [(30, 8), (4, target), (30, target), (4, 8), (4, other), (40, target),
                (30, target), (1, 1), (2, 2)]
        yield from orientations("padded-" + label, rows, True)


def tape(root, physical_reverse, omit=False):
    """Order complete BFS levels first. A cursor later reveals only a prefix."""
    rows = defaultdict(list)
    for s, t in EDGES:
        if omit and (s, t) == (5, 14):
            continue
        if physical_reverse:
            s, t = t, s
        rows[s].append(t)
    ordered = []
    frontier = [root]
    expanded = {root}
    while frontier:
        following = []
        for node in frontier:
            prev = 0
            for val in sorted(rows[node]):
                ordered.append((node, prev, val))
                prev = val
                if val not in expanded:
                    expanded.add(val)
                    following.append(val)
            ordered.append((node, prev, 0))
        frontier = following
    return ordered


def lifetime(bids):
    """Infer untouched occurrences from bid duration and delivery mask alone."""
    accrued = Counter()
    untouched, parked = [], []
    for i, (roots, ticks, mask) in enumerate(bids, 1):
        for side, root in enumerate(roots):
            cursor = side, root
            accrued[cursor] += ticks
            if mask & (1 << side):
                total = accrued.pop(cursor)
                if not total:
                    untouched.append((i, side, root))
                elif not ticks:
                    parked.append((i, side, root, total))
    return untouched, parked


class CellLimit(Exception):
    """Deterministic refusal in logical positions, independent of allocator size."""

    def __init__(self, bid, verdicts):
        self.bid = bid
        self.decided = len(verdicts)
        super().__init__(f"insufficient positions for bid {bid}")


def replay(case, tariff, meeting, *, omit=(), cell_limit=None):
    roots = tuple(set(values) for values in zip(*case.pairs))
    n = max(map(len, roots))
    width = min(n, WIDTHS[tariff] or n)
    clock = Ledger(width)
    tapes = {(side, r): tape(r, case.inverse ^ bool(side), r in omit and side == int(case.inverse))
             for side in (0, 1) for r in roots[side]}
    index = Counter()
    cache = {}
    counters = Counter()
    verdicts = {}
    bids, events, decisions = [], [], []
    for pair in dict.fromkeys(case.pairs):
        cursors = tuple(enumerate(pair))
        while True:
            if case.star and pair[0] == pair[1]:
                yes = pair[0] in VERTICES
                break
            f, r = ({x for _, _, x in tapes[c][:index[c]] if x} for c in cursors)
            if pair[1] in f or pair[0] in r:
                yes = True
                break
            if any(index[c] == len(tapes[c]) for c in cursors):
                yes = False
                break
            if meeting and f & r:
                yes = True
                break
            next_rows = [tapes[c][index[c]] for c in cursors]
            keys = [(side, node, prev) for side, (node, prev, _) in enumerate(next_rows)]
            if cell_limit is not None and len(set(clock.segments).union(keys)) > cell_limit:
                raise CellLimit(len(bids) + 1, verdicts)
            ticks, winners = clock.offer(keys, pair)
            bids.append((pair, ticks, sum(1 << s for s in winners)))
            counters["free_rounds"] += ticks == 0
            counters["ties"] += len(winners) == 2
            counters["bid_ticks"] += ticks
            for side in winners:
                cur = cursors[side]
                index[cur] += 1
                node, prev, value = next_rows[side]
                key = keys[side]
                service = clock.service(key, pair[side])
                fresh = key not in cache
                saturated = key in clock.saturated
                assert service or (saturated and not fresh and not ticks)
                if not omit:
                    assert cache.get(key, value) == value
                cache[key] = value
                counters["bid_untouched"] += service == 0
                counters["bid_saturated_deliveries"] += saturated
                counters["bid_saturated_first"] += saturated and fresh
                counters["edges"] += value != 0
                events.append((len(bids), *pair, side, index[cur], value, int(index[cur] == len(tapes[cur])),
                               node, prev, int(fresh), service))
        verdicts[pair] = yes
        decisions.append((len(bids), *pair, int(yes)))
    answers = [p for p in case.pairs if verdicts[p]]
    untouched, parked = lifetime(bids)
    assert untouched == [(bid, side, (s, t)[side]) for bid, s, t, side, *rest in events if not rest[-1]]
    totals = dict(rows=len(case.pairs), pairs=len(verdicts), sources=len(roots[0]), targets=len(roots[1]),
                  rounds=len(bids), events=len(events), items=len(cache), seeks=len(cache),
                  bid_cells=len(clock.segments), bid_steps=clock.steps, bid_activations=len(clock.activation),
                  bid_saturations=len(clock.saturated))
    for field in ("ties", "edges", "free_rounds", "bid_ticks", "bid_untouched",
                  "bid_saturated_first", "bid_saturated_deliveries"):
        totals[field] = counters[field]
    # Count deliveries, including END and paid parked copies, by oriented key.
    frequency = Counter((e[3], e[7], e[8]) for e in events)
    excess = sum(max(0, d - width) for d in frequency.values())
    totals["bid_excess"] = excess
    capped = totals["bid_saturations"]
    later = totals["bid_saturated_deliveries"] - capped
    assert excess <= min(later, (n - width) * capped)
    assert excess >= max(0, len(events) - width * len(cache))
    assert excess >= totals["bid_saturated_deliveries"] - (width - 1) * capped - totals["bid_saturated_first"]
    free, ties = totals["free_rounds"], totals["ties"]
    positive = totals["rounds"] - free
    assert len(untouched) <= later <= free + min(free, ties)
    assert totals["bid_saturations"] <= positive + min(positive, ties)
    if not omit:
        assert answers == case.truth(), (case, tariff, meeting, answers, case.truth())
    return dict(width=width, total=totals, answers=answers, bids=bids, events=events, decisions=decisions,
                untouched=untouched, parked=parked)


def matrix():
    for case in (*primary(), *controls()):
        for label in WIDTHS:
            for meet in (False, True):
                strategy = label + ("-meeting" if meet else "-paired")
                yield case, strategy, replay(case, label, meet)


def export(root):
    root.mkdir()
    (root / "graph.nt").write_text("".join(
        f"<urn:n{s:02}> <urn:p> <urn:n{t:02}> .\n" for s, t in EDGES))
    for case in (*primary(), *controls()):
        (root / (case.name + ".rq")).write_text(case.request() + "\n")
        (root / (case.name + ".srj")).write_text(json.dumps(case.answer(), indent=2) + "\n")


def emit():
    header = True
    for case, strategy, result in matrix():
        stats = result["total"]
        if header:
            print("case", "strategy", "width", "bindings", *stats, sep="\t")
            header = False
        print(case.name, strategy, result["width"], len(result["answers"]), *stats.values(), sep="\t")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    if len(sys.argv) == 1:
        emit()
    elif len(sys.argv) == 3 and sys.argv[1] == "--export":
        export(Path(sys.argv[2]))
    else:
        raise SystemExit("usage: oracle.py [--export NEW_DIRECTORY]")
