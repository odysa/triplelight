"""Walk a tied posting cut without constructing its full residual network.

Only increments and posting cells on which the two purchases disagree
participate. The cut pays a strictly positive price for both resources.
"""
from dataclasses import dataclass

from ..oracle.cut import _Flow


@dataclass(frozen=True)
class Move:
    """One closed residual step, expressed as prefix and cell count changes."""

    increments: tuple
    cells: int

    @property
    def events(self):
        return sum(delta for _, delta in self.increments)


def _sinks_first(flow):
    """Iterative Kosaraju traversal of the residual graph without either terminal."""
    def edges(v, transpose):
        for i in flow.edges[v]:
            w = flow.to[i]
            if w >= 2 and flow.capacity[i ^ transpose]:
                yield w

    seen, order = set(), []
    for start in range(2, len(flow.edges)):
        if start in seen:
            continue
        seen.add(start)
        stack = [(start, edges(start, 1))]
        while stack:
            v, it = stack[-1]
            for w in it:
                if w not in seen:
                    seen.add(w)
                    stack.append((w, edges(w, 1)))
                    break
            else:
                stack.pop()
                order.append(v)

    # Each SCC is now closed apart from edges to earlier components.
    while order:
        v = order.pop()
        if v in seen:
            seen.remove(v)
            component = [v]
            for u in component:
                for w in edges(u, 0):
                    if w in seen:
                        seen.remove(w)
                        component.append(w)
            yield component


def inventory(streams, lengths):
    return {key for root, k in lengths.items() for key in streams[root][:k]}


def moves(streams, certificates, before, after, a, b):
    """Require optimal endpoints at the same positive cell and delivery prices."""
    if min(a, b) <= 0:
        raise ValueError("a tied transition requires two positive prices")
    flow = _Flow()
    source, sink = flow.node(), flow.node()
    changes, implications = {}, []

    def token(root, amount):
        v = flow.node()
        changes[v] = root, amount
        return v

    # A threshold is allowed to disappear only if its replacement arrives.
    # Unchanged literals already true at both endpoints need no implication.
    marks = {root: set() for root in streams}
    replacements = []
    for (s, t), certificate in certificates.items():
        for x, y in certificate.clauses():
            literals = (("f", s), x), (("r", t), y)
            if any(min(before[root], after[root]) >= k for root, k in literals):
                continue
            old = [pair for pair in literals if before[pair[0]] >= pair[1]]
            new = [pair for pair in literals if after[pair[0]] >= pair[1]]
            if len(old) != 1 or len(new) != 1:
                raise ValueError("transition leaves a clause unsatisfied")
            replacements.append((old[0], new[0]))
            for root, k in literals:
                marks[root].add(k)

    changed = inventory(streams, before) ^ inventory(streams, after)
    cells, blocks = {}, {}
    for root, tape in streams.items():
        low, high = sorted((before[root], after[root]))
        if low == high:
            continue
        # Within each block no still-relevant clause can change truth.
        grow = after[root] > before[root]
        sign = 1 if grow else -1
        start, previous = low, None
        for stop in sorted(marks[root] | {high}):
            v = blocks[root, stop] = token(root, sign * (stop - start))
            if previous is not None:
                implications.append((v, previous) if grow else (previous, v))
            for key in tape[start:stop]:
                if key in changed:
                    if key not in cells:
                        cells[key] = token(None, sign)
                    # A new delivery needs its cell. Losing a cell requires
                    # first dropping every delivery that used it.
                    implications.append((v, cells[key]) if grow else (cells[key], v))
            start, previous = stop, v
    implications.extend((blocks[old], blocks[new]) for old, new in replacements)

    saved = spent = 0
    for v, (root, amount) in changes.items():
        cost = amount * (a if root is None else b)
        if cost < 0:
            flow.arc(source, v, -cost)
            saved -= cost
        else:
            flow.arc(v, sink, cost)
            spent += cost
    if saved != spent:
        raise ValueError("endpoints do not tie")
    for u, v in implications:
        flow.arc(u, v, saved + 1)
    if flow.cut(source, sink)[0] != saved:
        raise ValueError("a cheaper closed transition exists")

    for component in _sinks_first(flow):
        updates, delta = [], 0
        for v in component:
            root, amount = changes[v]
            if root is None:
                delta += amount
            else:
                updates.append((root, amount))
        step = Move(tuple(updates), delta)
        if b * step.events + a * step.cells:
            raise ArithmeticError("residual component changes the scalar cost")
        yield step
