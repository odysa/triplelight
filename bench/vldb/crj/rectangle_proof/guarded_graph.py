"""Literal event streams and disjoint class-payer factors on one predicate."""
from collections import defaultdict, deque
from dataclasses import dataclass

from .walks import Snapshot, term


MODES = ("Raw", "Group", "Coalesced", "Cells", "Marks", "Stream")
MAX = (1 << 128)-1


def checked(x):
    if not 0 <= x <= MAX:
        raise OverflowError("unsigned guarded count outside contract")
    return x


class RoleGraph:
    """Classify by complete neighborhoods on a single active predicate."""
    def __init__(self, graph, mode):
        if mode not in MODES:
            raise ValueError("unknown projection")
        self.graph, self.mode = graph, mode
        self.maps = {}, {}
        for side in (0, 1):
            first = {}
            for v, row in sorted(graph._edges[side].items()):
                if row:
                    self.maps[side][v] = first.setdefault(tuple(row), v)
        self.active = set(self.maps[0]) | set(self.maps[1])

    def role(self, side, vertex):
        if self.mode == "Raw":
            return vertex
        return self.maps[side].get(vertex)

    def stream(self, side, key):
        queue, expanded = deque([key]), {key}
        live = self.mode in ("Cells", "Marks", "Stream")
        while queue:
            current = queue.popleft()
            marked = set()
            for v in self.graph._edges[side].get(current, ()):
                reached = self.role(1-side, v)
                cont = self.role(side, v)
                if reached is None:
                    raise ArithmeticError("positive event without terminal key")
                if self.mode in ("Coalesced", "Cells"):
                    group = reached, cont
                elif self.mode in ("Marks", "Stream"):
                    group = cont
                else:
                    group = v
                if reached != v and (group in marked or live and cont is None):
                    continue
                marked.add(group)
                if (cont is not None or not live) and cont not in expanded:
                    expanded.add(cont)
                    queue.append(cont)
                yield v, reached, False
            yield None, None, not queue


@dataclass(frozen=True)
class Slot:
    literal: int
    owner: int | None
    rank: int


class Factor:
    def __init__(self, role, side, bag, star, stats):
        self.mass, self.first, self.more = {}, {}, {}
        self.terms, self.extra = [], set()
        self.bag = {}
        for v, w in bag:
            term(v)
            term(w)
            stats["input_items"] += 1
            if w == 0:
                continue
            stats["input_roles"] += 1
            key = role.role(side, v)
            self.bag[v] = checked(self.bag.get(v, 0)+w)
            self.mass[key] = checked(self.mass.get(key, 0)+w)
            if key not in self.first:
                self.first[key] = v
            elif star and self.first[key] != v and key not in self.more:
                self.more[key] = v
            else:
                continue
            self.terms.append((key, v))

    def select(self):
        self.slots, self.literal, self.by_owner = [], {}, {}
        for key, v in self.terms:
            if self.first[key] == v or key in self.extra:
                row = Slot(v, key, len(self.slots))
                self.slots.append(row)
                self.literal[v] = row.rank
                self.by_owner.setdefault(key, []).append(row)


class Product:
    """One designated paying ordinal for each nonempty class cell."""
    def __init__(self, graph, left, right, star, stats):
        self.graph, self.star, self.stats = graph, star, stats
        self.a = a = Factor(graph, 0, left, star, stats)
        self.b = b = Factor(graph, 1, right, star, stats)
        self.axes = a, b
        self.diag = defaultdict(dict)
        self.identity = 0
        if star:
            for v, x in a.bag.items():
                stats["input_diagonal_tests"] += 1
                if v not in b.bag:
                    continue
                i, j = graph.role(0, v), graph.role(1, v)
                amount = checked(x*b.bag[v])
                self.diag[i][j] = checked(self.diag[i].get(j, 0)+amount)
                if v in graph.active:
                    self.identity = checked(self.identity+amount)
                stats["diagonal_terms"] += 1
            for i, costs in self.diag.items():
                for j in costs:
                    stats["collision_tests"] += 1
                    if a.first[i] == b.first[j] and self.due(i, j):
                        stats["collisions"] += 1
                        if j in b.more:
                            b.extra.add(j)
                        elif i in a.more:
                            a.extra.add(i)
                        else:
                            raise ArithmeticError("missing representative")
        a.select()
        b.select()
        self.enabled = bool(graph.active and a.mass and b.mass)
        stats.update(left=len(a.slots), right=len(b.slots), diagonal=self.identity)
        stats["selected_slots"] += len(a.slots)+len(b.slots)

    def due(self, s, t):
        self.stats["due_lookups"] += 1
        return checked(self.a.mass[s]*self.b.mass[t])-self.diag.get(s, {}).get(t, 0)

    def payer(self, s, t):
        self.stats["payer_tests"] += 1
        a, b = self.a.by_owner[s], self.b.by_owner[t]
        if not self.star or a[0].literal != b[0].literal:
            return a[0].rank, b[0].rank
        if len(b) == 2:
            return a[0].rank, b[1].rank
        if len(a) == 2:
            return a[1].rank, b[0].rank
        return None


def scalar(graph, left, right, star):
    """Literal relation closure and raw bag aggregation, independent of grouping."""
    active = set(graph._edges[0]) | set(graph._edges[1])
    yes = graph.closure({v for v, _ in left}, True, False)
    return checked(sum(x*y for s, x in left for t, y in right
                       if t in yes[s] or star and s == t and s in active))


def fixture(arcs, left, right):
    triples = set(arcs)
    return Snapshot({u for a in triples for u in a}, triples), left, right
