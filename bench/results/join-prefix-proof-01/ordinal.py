"""Certify a single output address with partially ranked inverse postings."""
from bisect import bisect_left
from itertools import chain

from certify import mobile_graph, residual
from coordinates import disclosure


def split_runs(weights, rows, visible=(), ranked=()):
    """Expose the observation model as gaps, including fixed one-slot gaps."""
    m = len(weights)
    known = dict(disclosure(rows, visible, ranked))
    cuts = [[] for _ in weights]
    for i, (g, j) in known.items():
        if j is not None:
            cuts[g].append(i)
    base = []
    expanded = []
    for g, positions in enumerate(cuts):
        base.append(len(expanded))
        expanded.extend([weights[g]] * (1 + len(positions)))

    def name(g, i):
        # A ranked anchor is a forced occurrence in the piece ending
        # at that position. Every subsequent copy uses a new piece.
        return base[g] + bisect_left(cuts[g], i)

    start = 0
    allowed = []
    witness = []
    for row in rows:
        if tuple(row) != tuple(sorted(set(row))) or any(not 0 <= g < m for g in row):
            raise ValueError("invalid row")
        left = 0
        low = 0
        for j, high in enumerate((*row, m)):
            if high != m and start + j not in known:
                continue
            if left < j:
                allowed.append(tuple(name(g, start+left) for g in range(low, high)))
                witness.append(tuple(name(g, start+left) for g in row[left:j]))
            if high != m:
                fixed = (name(high, start+j),)
                allowed.append(fixed)
                witness.append(fixed)
            left = j+1
            low = high+1
        start += len(row)
    return expanded, allowed, witness


def replace_row(m, allowed, rows, t, k, g):
    """Return a filling with label g at offset k in gap t, if feasible.

    Reuse the rest of the witness. Reinsert only the memberships of gap t
    using alternating paths. Each row and column has the prescribed sum.
    """
    domain = allowed[t]
    new = [tuple(j for j in domain if j < g), (g,), tuple(j for j in domain if j > g)]
    sizes = (k, 1, len(rows[t])-k-1)
    if any(len(d) < n for d, n in zip(new, sizes, strict=True)):
        return None
    domains = allowed[:t] + new + allowed[t+1:]
    used = [set(row) for row in rows]
    free = used[t]
    used[t:t+1] = [set(), set(), set()]
    back = [set() for _ in range(m)]
    for i, row in enumerate(used):
        for j in row:
            back[j].add(i)

    def augment(root):
        todo = [root]
        discovered = {root}
        source = {}
        previous = {}
        for i in todo:
            for j in domains[i]:
                if j in used[i] or j in source:
                    continue
                source[j] = i
                if j in free:
                    free.remove(j)
                    while True:
                        i = source[j]
                        used[i].add(j)
                        back[j].add(i)
                        if i == root:
                            return True
                        j = previous[i]
                        used[i].remove(j)
                        back[j].remove(i)
                for other in back[j]:
                    if other not in discovered:
                        previous[other] = j
                        todo.append(other)
                        discovered.add(other)
        return False

    for i, n in enumerate(sizes, t):
        for _ in range(n):
            if not augment(i):
                return None
    if free:
        raise AssertionError("unused supply")
    return domains, [tuple(sorted(row)) for row in used]


def stable_prefix(weights, domains, rows, gap):
    """Is the mass in the first gap rows constant over feasible fillings?"""
    m = len(weights)
    adj = mobile_graph(residual(m, domains, rows))
    potential = [None] * len(adj)
    for first, val in enumerate(potential):
        if val is not None:
            continue
        potential[first] = 0
        todo = [first]
        while todo:
            x = todo.pop()
            for y in adj[x]:
                label, i = sorted((x, y))
                fee = weights[label] if i-m < gap else 0
                target = potential[x] + (fee if x == i else -fee)
                if potential[y] is None:
                    potential[y] = target
                    todo.append(y)
                elif potential[y] != target:
                    return None
    return sum(weights[g] for g in chain.from_iterable(rows[:gap]))


def window(instance, slot):
    """Return the half-open interval of ranks certainly at this slot
    with exact local ordinals, or None when its left boundary can vary.
    """
    weights, allowed, rows = instance
    pos = slot
    if pos < 0:
        raise ValueError("slot outside block")
    for t, row in enumerate(rows):
        if pos < len(row):
            break
        pos -= len(row)
    else:
        raise ValueError("slot outside block")
    prefix = None
    minimum = weights[row[pos]]
    for g in allowed[t]:
        result = replace_row(len(weights), allowed, rows, t, pos, g)
        if result is None:
            continue
        p = stable_prefix(weights, *result, t+1)
        if p is None or (prefix is not None and prefix != p):
            return None
        prefix = p
        minimum = min(minimum, weights[g])
    if prefix is None:
        raise AssertionError("lost the given witness")
    return prefix, prefix+minimum


def address(weights, rows, rank, visible=(), ranked=()):
    """Return (slot, inner_ordinal) if fixed across all completions."""
    if rank < 0 or any(not isinstance(w, int) or w < 0 for w in weights):
        raise ValueError("ranks and weights must be nonnegative integers")
    instance = split_runs(weights, rows, visible, ranked)
    total = 0
    for i, g in enumerate(chain.from_iterable(rows)):
        if rank < total + weights[g]:
            span = window(instance, i)
            if span is not None and span[0] <= rank < span[1]:
                return i, rank - span[0]
            return None
        total += weights[g]
    raise IndexError("rank outside join")
