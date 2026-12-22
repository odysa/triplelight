"""Enumerate legal histories independently of the event-partition ranker."""

from collections import Counter
from itertools import combinations, product

from . import role_cutless as model, role_finger as finger
from .role_costs import require


def interleavings(m):
    """All orders with two strictly delayed literals per owner, sorted by leader."""
    def place(remaining, prefix):
        if not remaining:
            yield tuple(prefix)
        else:
            first, *rest = remaining
            for pair in combinations(rest, 2):
                yield from place([x for x in rest if x not in pair], [*prefix, (first, *pair)])
    return place([4*(i+1) for i in range(3*m)], [])


def histories(owners):
    """Choose prior and current lists, then put a private minimum between any two owner minima."""
    keys = [owner[0] for owner in owners]
    for presences in product(range(3), repeat=len(owners)):
        prior = [(k, True) for k, p in zip(keys, presences, strict=True) if p == 1]
        current = [(x, x == group[0]) for group, p in zip(owners, presences, strict=True)
                   if p == 2 for x in set(group)]
        for marker in (0, *(x+1 for x in keys)):
            yield prior, sorted(current + [(marker, True)])


def verify(owners, instrumented):
    register = model.Register(owners, instrumented)
    result = {}
    for earlier, current in histories(owners):
        keys = register.keys
        state = register.empty
        for leader, _ in earlier:
            state, _ = register.emit(state, leader)
        state, _ = register.emit(state, None)
        before = {x for x, _ in earlier}
        now = set()
        last_probe = -1
        for literal, leader in current:
            state, trace = register.emit(state, literal, leader)
            possible = sum(1 << i for i, x in enumerate(keys)
                           if x > last_probe and x not in before and x not in now)
            path = []
            if leader:
                _, _, path = finger.probe(keys, possible, literal)
                last_probe = literal
                if literal in keys:
                    now.add(literal)
            require(trace == path, "comparison path")
            answers = []
            after_end = []
            for x, *z in owners:
                for threshold in z:
                    answers.append((x in before or x in now and literal >= threshold,
                                    instrumented and x in now))
                    after_end.append((x in before or x in now, False))
            suffix = tuple(i for i, x in enumerate(keys)
                           if x > last_probe and x not in before and x not in now)
            exposed = (suffix[0], suffix[-1]) if len(suffix) > 1 else suffix
            signature = (tuple(answers), tuple(after_end), exposed)
            if signature in result:
                require(result[signature] == state, "unnecessary distinction")
            else:
                require(register.signature(state) == signature, "wrong observations")
                require(register.unrank(register.rank(state)) == state, "rank round trip")
                result[signature] = state
    require(len(result) == register.states, "state count")
    return len(result)


def exhaustive():
    totals = Counter()
    for m in range(4):
        for order in interleavings(m):
            totals["orders"] += 1
            for flag, key in enumerate(("truth", "instrumented")):
                totals[key] += verify(order, bool(flag))
    return totals


if __name__ == "__main__":
    print(dict(exhaustive()))
