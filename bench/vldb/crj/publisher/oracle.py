"""Exact event costs from ordinary, unpruned prefixes. See README.md."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations


@dataclass(frozen=True)
class Work:
    edges: int
    ends: int

    @property
    def events(self):
        return self.edges + self.ends


@dataclass(frozen=True)
class Plan:
    """Publisher IDs are zero-based first-occurrence positions in the input bag."""
    publisher_rows: tuple[int, ...]
    work: Work


@dataclass(frozen=True)
class Result:
    accepted: tuple[bool, ...]
    plain: Work
    fixed: Plan
    best_one: Plan
    distinct: Work
    composable: Plan | None


def _label(x):
    if type(x) is not int or x < 0:
        raise ValueError("expected a bound nonnegative integer label")
    return x


def _prefix(adj, origin, goal):
    """Return completed postings and the number of edges in a winning prefix.

    The common goal, if encountered, terminates a posting at a fixed rank.
    Test the edge before deduplication so a nonempty self-return can win.
    """
    queue, discovered = [origin], {origin}
    for index, v in enumerate(queue):
        for rank, y in enumerate(adj.get(v, ()), 1):
            if y == goal:
                return queue[:index], (v, rank)
            if y not in discovered:
                queue.append(y)
                discovered.add(y)
    return queue, None


def _optimum(plain, adj, frequency, closures, slots):
    """Every covered vertex retains exactly one paid full posting."""
    def plan(selected):
        covered = set().union(*(closures[i] for i in selected))
        edges, ends = plain.edges, plain.ends
        for v in covered:
            saved = frequency[v] - 1
            edges -= saved * len(adj.get(v, ()))
            ends -= saved
        return Plan(selected, Work(edges, ends))

    # Nonnegative marginal savings permit filling every available slot,
    # even if a later publisher reaches only vertices already covered.
    choices = combinations(closures, min(slots, len(closures)))
    return min(map(plan, choices), key=lambda p: (p.work.events, p.publisher_rows))


def evaluate(edges, pairs, *, reverse=False, inverse=False, plus=True,
             predicate_known=True, domain=(), composable=None):
    """Analyze one atomic path between two bound variables with a common goal.

    Edges are stored pairs for the selected predicate. Domain may add terms
    incident to other predicates. Pairs preserve query order and duplicates.
    The optional composable=k comparator allows up to k distinct negative
    publishers. Break event ties by using as many slots as possible, then
    by earliest tuple of first row positions. Selection can be exponential.
    """
    if any(type(flag) is not bool for flag in (reverse, inverse, plus, predicate_known)):
        raise ValueError("direction, closure and predicate flags must be Boolean")
    if composable is not None and (type(composable) is not int or composable < 0):
        raise ValueError("expected a nonnegative publisher count")
    rows = [(_label(t), _label(s)) if reverse else (_label(s), _label(t)) for s, t in pairs]
    if not rows or any(t != rows[0][1] for _, t in rows):
        raise ValueError("expected a nonempty batch with one common goal")
    goal = rows[0][1]
    active = set(map(_label, domain))
    outgoing = defaultdict(set)
    for u, v in edges:
        if not predicate_known:
            raise ValueError("absent predicate cannot have edges")
        x, y = (_label(v), _label(u)) if reverse != inverse else (_label(u), _label(v))
        active.update((x, y))
        outgoing[x].add(y)
    adj = {u: sorted(ys) for u, ys in outgoing.items()}

    answers, closures = {}, {}
    frequency, winning = Counter(), {}
    owner, closed = (), set()
    paid_edges = paid_ends = saved_edges = saved_ends = 0
    for row, (s, _) in enumerate(rows):
        if s in answers:
            continue
        if not plus and s == goal:
            answers[s] = s in active
            continue
        if not predicate_known:
            answers[s] = False
            continue
        completed, hit = _prefix(adj, s, goal)
        answers[s] = hit is not None
        for v in completed:
            degree = len(adj.get(v, ()))
            paid_edges += degree
            paid_ends += 1
            frequency[v] += 1
            if v in closed:
                saved_edges += degree
                saved_ends += 1
        if hit is not None:
            v, rank = hit
            paid_edges += rank
            winning[v] = rank
        elif s != goal:
            closures[row] = set(completed)
            if not owner:
                # Publish only after the entire first eligible root is paid.
                owner, closed = (row,), closures[row]

    # No winning posting can also be completed, since the goal is fixed.
    distinct_edges = sum(len(adj.get(v, ())) for v in frequency) + sum(winning.values())
    plain = Work(paid_edges, paid_ends)
    fixed = Plan(owner, Work(paid_edges - saved_edges, paid_ends - saved_ends))
    return Result(
        accepted=tuple(answers[s] for s, _ in rows),
        plain=plain,
        fixed=fixed,
        best_one=_optimum(plain, adj, frequency, closures, 1),
        distinct=Work(distinct_edges, len(frequency)),
        composable=None if composable is None else _optimum(plain, adj, frequency, closures, composable),
    )
