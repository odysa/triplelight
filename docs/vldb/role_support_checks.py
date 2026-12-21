"""Tiny products and checkpoint families for the terminal support proof."""

from collections import Counter
from itertools import combinations, product

from bench.vldb.crj.oracle.graph import Graph
from .role_costs import require
from .role_prefixes import Mask, Projection
from .role_retirement import PAIRED


def factors(entries, owner):
    result = Counter()
    for x, w in entries:
        if w:
            result[owner[x]] += w
    return result


class Search:
    """Use fully decoded independent tapes. Only the compact run drops direct hits."""

    def __init__(self, tape, destinations):
        self.tape = tape.steps
        self.destinations = destinations
        self.hits = set()
        self.literals = set()
        self.position = 0

    def step(self, available):
        owner, seen = self.tape[self.position]
        self.position += 1
        if seen is not None:
            key = self.destinations[seen]
            if available is None or key in available:
                self.hits.add(key)
            self.literals.add(seen)
        return owner, seen

    def exhausted(self):
        return self.position == len(self.tape)


def solve(model, left, right, star, order, compact):
    # Diagonal entries remove all original identities from the positive
    # product, including terms outside the graph. Pay only active identities.
    x, y = factors(left, model.source), factors(right, model.target)
    diag = Counter()
    result = 0
    if star:
        for (u, a), (v, b) in product(left, right):
            if u == v and a*b:
                diag[model.key(u, v)] += a*b
                if u in model.active:
                    result += a*b

    columns = {}
    paid = set()
    events = {}
    why = Counter()
    for i, s in enumerate(x):
        cursor = Search(model.forward[s], model.target)
        for j, t in enumerate(y):
            mass = x[s]*y[t] - diag[s, t]
            if t in paid:
                cursor.hits.discard(t)
                continue
            if mass:
                trace = []
                if t in cursor.hits:
                    yes = True
                elif cursor.exhausted():
                    yes = False
                else:
                    if t not in columns:
                        columns[t] = Search(model.reverse[t], model.source)
                    back = columns[t]
                    while True:
                        if t in cursor.hits or s in back.hits:
                            yes = True
                            break
                        if cursor.exhausted() or back.exhausted():
                            yes = False
                            break
                        if order == "Meeting" and not cursor.literals.isdisjoint(back.literals):
                            yes = True
                            why["meetings"] += 1
                            break
                        trace.append((0, *cursor.step(tuple(y)[j:] if compact else None)))
                        if order == "Early" and (t in cursor.hits or cursor.exhausted()):
                            yes = t in cursor.hits
                            break
                        trace.append((1, *back.step(tuple(x)[i:] if compact else None)))
                if trace:
                    events[i, j] = tuple(trace)
                if yes:
                    result += mass
            if compact:
                cursor.hits.discard(t)
                if t in columns:
                    reverse = columns[t]
                    reverse.hits.discard(s)
                    if reverse.exhausted() or len(reverse.hits) == len(x) - i - 1:
                        why["end" if reverse.exhausted() else "full"] += 1
                        for h in reverse.hits:
                            result += x[h]*y[t] - diag[h, t]
                        del columns[t]
                        paid.add(t)
    return result, events, why


def check_tiny():
    vertices = range(3)
    # ID 3 occurs in both factors but is not a vertex. Zero weights
    # vanish before projection. ID 1 is active via another predicate.
    left = [(3, 2), (0, 3), (1, 0), (2, 1), (1, 5), (0, 2)]
    right = [(2, 2), (3, 1), (1, 2), (1, 0), (0, 3), (2, 7)]
    pairs = list(product(range(4), repeat=2))
    totals = Counter()
    for mask in range(1 << 9):
        edges = {(s, t) for s, t in product(vertices, repeat=2) if mask >> (3*s+t) & 1}
        active = {1} | {x for e in edges for x in e}
        graph = Graph(active, sorted(edges))
        for k in vertices:
            edges |= {(s, t) for s in vertices for t in vertices if (s, k) in edges and (k, t) in edges}
        for inverse, refined in product((False, True), repeat=2):
            model = Projection(graph, pairs, literal=True, inverse=inverse, joint=refined,
                               other_predicates=[(1, 1, 1)], mask=Mask(continuation="global"))
            for star in (False, True):
                expected = sum(a*b for (s, a), (t, b) in product(left, right)
                               if ((t, s) if inverse else (s, t)) in edges or
                               (star and s == t and s in active))
                for policy in PAIRED:
                    orig, trace, log = solve(model, left, right, star, policy, False)
                    value, replay, stats = solve(model, left, right, star, policy, True)
                    require(orig == value == expected and trace == replay and
                            log["meetings"] == stats["meetings"], "wrong compressed suffix")
                    totals.update(stats)
                    totals["products"] += 1
                    totals["events"] += sum(map(len, trace.values()))
    return totals


def checkpoint(m, supports):
    n, k = len(supports), len(supports[0])
    require(0 < k < m and all(len(s) == k for s in supports), "nontrivial column size")
    pad = list(range(n*(k+4)))
    v = range(len(pad), len(pad) + n)
    u = range(v.stop, v.stop + n)
    sources = range(u.stop, u.stop + m + 1)
    targets = range(sources.stop, sources.stop + n)
    edges = {(sources[0], x) for x in pad}
    for s in sources[1:]:
        edges.update((s, x) for x in pad[:2*n])
    for j, (t, group) in enumerate(zip(targets, supports, strict=True)):
        edges.update([(sources[0], v[j]), (v[j], t), (u[j], t)])
        for i, s in enumerate(sources[1:]):
            edges.add((s, t if i in group else u[j]))
    return sorted(edges), list(sources), list(targets)


def check_information(m=4, n=3, k=2):
    signatures = set()
    controls = set()
    choices = list(combinations(range(m), k))
    cases = 0
    for sets in product(choices, repeat=n):
        edges, left, right = checkpoint(m, sets)
        graph = Graph(range(right[-1] + 1), edges)
        degrees = tuple(tuple(len(row.get(x, [])) for x in sorted(graph.nodes))
                        for row in graph.orient(False))
        model = Projection(graph, list(product(left, right)), literal=True,
                           other_predicates=[(x, 1, x) for x in graph.nodes])
        for policy in PAIRED:
            value, events, stats = solve(model, [(x, 1) for x in left], [(t, 1) for t in right],
                                         False, policy, True)
            require(value == (m+1)*n and not stats["meetings"], "lost positive demand")
            require(all(len(events[0, j]) == 2*(k+4) for j in range(n)), "wrong checkpoint")
            controls.add(degrees)
            word = tuple((i+1, j) not in events for i in range(m) for j in range(n))
            require(word == tuple(i in sets[j] for i in range(m) for j in range(n)),
                    "support does not follow trace")
            signatures.add(word)
            for j, group in enumerate(sets):
                missing = [i for i in range(m) if i not in group]
                for p, i in enumerate(missing):
                    trace = events[i+1, j]
                    require(len(trace) == (2 if p else 4) and trace[-1][2] == left[i+1],
                            "unexpected suffix")
            cases += 1
    require(len(controls) == 1 and len(signatures) == len(choices)**n, "indistinguishable histories")
    return dict(matrices=len(signatures), schedules=cases)


if __name__ == "__main__":
    print(dict(check_tiny()))
    print(check_information())
