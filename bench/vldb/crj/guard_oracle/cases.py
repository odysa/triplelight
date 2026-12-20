"""Independent solution-bag oracle. Every triple in a graph is a set element."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from itertools import product
import json


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@dataclass
class Case:
    key: str
    arity: int
    atoms: tuple
    graphs: dict
    scope: str
    seeds: list
    optional: bool

    def frames(self):
        """Bind GRAPH ?g per seed. A FROM merge is a set union over shared IRI IDs."""
        for i, row in enumerate(self.seeds):
            bound = {k: v for k, v in row.items() if v is not None}
            if self.scope == "graph_var":
                for name in (7, 8):
                    if bound.get("g", name) == name:
                        yield i, name, dict(bound, g=name), self.graphs[name]
            elif self.scope == "merge":
                yield i, "merge", bound, self.graphs[7] | self.graphs[8]
            else:
                name = 0 if self.scope == "default" else 7
                yield i, name, bound, self.graphs[name]

    def signature(self):
        return [self.key, self.arity, self.atoms, {k: sorted(v) for k, v in self.graphs.items()},
                self.scope, self.seeds, self.optional]


def mapped(row):
    # Represent each projected binding by the IDs of x, u and g.
    # Zero is reserved for unbound in this synthetic projection only.
    return tuple(row.get(k) or 0 for k in ("x", "u", "g"))


def brute(atoms, graph, seed):
    """Nested loops in syntactic order, binding through repeated occurrences."""
    rows = [seed]
    for atom in atoms:
        out = []
        for old in rows:
            for triple in graph:
                new = old.copy()
                for pattern, value in zip(atom, triple, strict=True):
                    actual = new.setdefault(pattern, value) if isinstance(pattern, str) else pattern
                    if actual != value:
                        break
                else:
                    out.append(new)
        rows = out
    return Counter(map(mapped, rows))


class Truth:
    def __init__(self, case):
        self.case = case
        self.frames = list(case.frames())
        self.rows = [brute(case.atoms, graph, seed) for _, _, seed, graph in self.frames]
        self.expected = self.combine([False] * len(self.rows))
        self.sha = digest(sorted(self.expected.items()))

    def combine(self, pruned, *, lose_optional=False):
        answer = Counter()
        extended = set()
        for (i, _, _, _), bag, skip in zip(self.frames, self.rows, pruned, strict=True):
            if bag and not skip:
                answer.update(bag)
                extended.add(i)
        if self.case.optional and not lose_optional:
            for i, row in enumerate(self.case.seeds):
                if i not in extended:
                    answer[mapped(row)] += 1
        return answer


def patterns(n):
    spokes = []
    for i in range(n):
        leaf = 77 if i % 3 == 2 else f"y{i}"
        spokes.append((leaf, 100 + i, "x") if i % 2 else ("x", 100 + i, leaf))
    # Interleave one independent factor. It has duplicate projection keys.
    spokes.insert(1, ("u", 200, "v"))
    return tuple(spokes)


def graph(supports):
    edges = {(9, 200, 40), (9, 200, 41), (10, 200, 42)}
    # Keep predicates and anchored terms in the dictionary even when
    # a role is empty. These unrelated triples never match a query atom.
    edges.update((100 + i, 255, 77) for i in range(len(supports)))
    for i, support in enumerate(supports):
        for key in support:
            if i % 3 == 2:
                leaves = [77]
            elif i == 0 and key % 2 == 1:
                leaves = [51, 52]
            else:
                leaves = [51]
            for leaf in leaves:
                edges.add((leaf, 100 + i, key) if i % 2 else (key, 100 + i, leaf))
    return edges


def schedule():
    # Full Cartesian support-set combinations on a three-key universe.
    for n in (2, 3):
        for i, masks in enumerate(product(range(8), repeat=n)):
            keys = [[k+1 for k in range(3) if mask >> k & 1] for mask in masks]
            yield Case(f"all-{n}-{i}", n, patterns(n), {0: graph(keys)}, "default", [{}], False)

    mixed = [dict(x=1), dict(x=None, y0=52), dict(x=1), dict(u=11), dict(y0=None, g=7)]
    for n in range(2, 6):
        universe = set(range(1, n + 1))
        full = [universe] * n
        sparse = [[1]] + [[2]] * (n - 1)
        regimes = {
            "cover": [universe - {j} for j in sorted(universe)],
            "holes": [list(range(1 + j % 2, 16, 2)) for j in range(n)],
            "end": [list(range(1 + j % 2, 16, 2)) + [17] for j in range(n)],
            "interval": sparse,
            "live": full,
        }
        for kind, sets in regimes.items():
            # Alternate a live default versus disjoint named graph and
            # the converse. A merge can have matches absent from both inputs.
            left = graph(sets)
            right = graph(full if kind != "live" else sparse)
            other = graph([[]] * n)
            other.update((j, 100, 51) for j in universe)
            for scope, partial, optional in product(
                    ("default", "named", "graph_var", "merge"), (False, True), (False, True)):
                key = f"{kind}-{n}-{scope}-{int(partial)}-{int(optional)}"
                yield Case(key, n, patterns(n), {0: left, 7: right, 8: other}, scope,
                           mixed if partial else [{}], optional)
        # A deliberately unfavorable control for delaying a count of the
        # independent factor. The predicate is known but its support is empty.
        absent = {edge for edge in graph(regimes["end"]) if edge[1] != 200}
        absent.add((200, 255, 77))
        for scope, partial, optional in product(
                ("default", "named", "graph_var", "merge"), (False, True), (False, True)):
            key = f"absent-{n}-{scope}-{int(partial)}-{int(optional)}"
            yield Case(key, n, patterns(n), {0: absent, 7: absent, 8: absent}, scope,
                       mixed if partial else [{}], optional)
    # All single-column projections overlap but the two equations conflict.
    cycle = {0: {(1, 100, 1), (2, 100, 2), (1, 101, 2), (2, 101, 1), (9, 200, 40)}}
    for partial in (False, True):
        yield Case(f"cycle-{int(partial)}", 2, (("x",100,"y0"), ("u",200,"v"), ("y0",101,"x")),
                   cycle, "default", mixed if partial else [{}], False)
