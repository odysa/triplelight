"""Incremental bipartite minimum cover on implicit prefix rectangles.

A clause ((source, a), (target, b)) includes all unit edges between
the first a forward tokens and the first b reverse tokens. Roles are
distinct even when the two IDs coincide. No rectangle is materialized.
"""
from collections import defaultdict, deque


def _alternating(clauses, matching):
    """Return right predecessors and an optional exposed right token.

    The first unmatched left token per source reaches every neighbor of
    all later unmatched tokens. Neighbors in each right column also form
    a prefix, so each right token enters the search at most once.
    """
    rows = defaultdict(list)
    for (s, a), right in clauses:
        rows[s].append((a, right))
    # A new reached left token activates only rectangles that were
    # still hidden. Each rectangle is removed once in this search.
    for row in rows.values():
        row.sort(key=lambda edge: edge[0])
    inverse = {right: left for left, right in matching.items()}
    work = deque()
    for s in rows:
        i = 1
        while (s, i) in matching:
            i += 1
        work.append((s, i))

    parent, seen = {}, {}
    while work:
        s, i = left = work.popleft()
        row = rows[s]
        while row and row[-1][0] >= i:
            _, (t, b) = row.pop()
            if seen.get(t, 0) >= b:
                continue
            for j in range(seen.get(t, 0) + 1, b + 1):
                right = t, j
                parent[right] = left
                if right not in inverse:
                    return parent, right
                work.append(inverse[right])
            seen[t] = b
    return parent, None


def _lengths(tokens):
    lengths = {}
    for root, position in tokens:
        lengths[root] = max(position, lengths.get(root, 0))
    return lengths


class Frontier:
    """Retain a matching and only the forest needed by the canonical cut."""

    def __init__(self, policy="cut"):
        self._matching = {}
        self._forest = []
        self._policy = policy
        self._reverse = False
        self._sizes = None

    @property
    def rank(self):
        return len(self._matching)

    @property
    def size(self):
        return len(self._matching) + len(self._forest)

    def pair(self, left, right):
        """During the paired prefix every failure contributes a disjoint edge."""
        self._matching[left] = right

    def insert(self, left, right):
        """Restore the canonical cover after a failed next-increment test.

        Extending either current prefix by one satisfies the new rectangle,
        so the maximum matching can grow only once. All older matched edges
        remain valid throughout the search, including its second pass.
        """
        clauses = list(self._matching.items())
        clauses.extend(self._forest)
        clauses.append((left, right))
        parent, end = _alternating(clauses, self._matching)
        grew = end is not None
        if grew:
            while end is not None:
                vertex = parent[end]
                previous = self._matching.get(vertex)
                self._matching[vertex] = end
                end = previous
            parent, end = _alternating(clauses, self._matching)
            if end is not None:
                raise ArithmeticError("a next-increment clause increased the rank twice")

        # At a rank increase both old + one new left and old + one
        # new right are minimum covers. Each extreme contains every
        # previously purchased token on its preferred side.
        compare = grew and self._policy == "near" and self._sizes is not None
        if self._policy == "alternate" and grew and self._sizes is not None:
            self._reverse = not self._reverse
        if self._reverse or compare:
            swapped = {r: l for l, r in self._matching.items()}
            opposite, end = _alternating(((r, l) for l, r in clauses), swapped)
            if end is not None:
                raise ArithmeticError("opposite search found an augmenting path")
            if compare:
                left_cost = self.rank - len(parent) - self._sizes[0]
                right_cost = self.rank - len(opposite) - self._sizes[1]
                self._reverse = right_cost < left_cost

        # Select all reached vertices on the opposite side and the
        # remaining matched ones, one endpoint per matching edge.
        if self._reverse:
            self._forest = list(opposite.items())
            forward = _lengths(opposite)
            reverse = _lengths(r for l, r in self._matching.items() if l not in opposite)
        else:
            self._forest = [(l, r) for r, l in parent.items()]
            forward = _lengths(l for l, r in self._matching.items() if r not in parent)
            reverse = _lengths(parent)
        self._sizes = sum(forward.values()), sum(reverse.values())
        if sum(self._sizes) != self.rank:
            raise ArithmeticError("the canonical cover is not a prefix allocation")
        return forward, reverse
