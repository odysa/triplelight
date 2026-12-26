"""Online controls and the common-goal input contract. See README.md."""

from collections import deque
from dataclasses import dataclass
from math import isqrt

from .sweep import Prices, sweep


@dataclass(frozen=True)
class Work:
    selected: int
    opposite: int
    unique_selected: int
    edges: int
    skips: int
    publications: int
    covered: int
    paid_roots: int

    @property
    def events(self):
        return self.selected + self.opposite

    @property
    def distinct(self):
        return self.unique_selected + self.opposite


@dataclass(frozen=True)
class Result:
    accepted: tuple[bool, ...]
    prices: Prices
    paired: Work
    funded: Work
    balanced: Work
    product: Work
    capped_product: Work
    streaming_product: Work | None


@dataclass(frozen=True)
class Batch:
    forward: dict[int, tuple[int, ...]]
    opposite: dict[int, tuple[int, ...]]
    goal: int
    roots: tuple[int, ...]
    bag: tuple[int, ...]
    free: dict[int, bool]
    reverse: bool


def _label(x):
    if type(x) is not int or x < 0:
        raise ValueError("expected a bound nonnegative integer label")
    return x


def prepare(edges, pairs, *, reverse=False, inverse=False, plus=True,
            predicate_known=True, domain=()):
    if any(type(flag) is not bool for flag in (reverse, inverse, plus, predicate_known)):
        raise ValueError("direction, closure and predicate flags must be Boolean")
    rows = [(_label(t), _label(s)) if reverse else (_label(s), _label(t)) for s, t in pairs]
    if not rows or any(t != rows[0][1] for _, t in rows):
        raise ValueError("expected a nonempty batch with one common goal")

    active = set(map(_label, domain))
    forward, opposite = {}, {}
    for s, t in edges:
        if not predicate_known:
            raise ValueError("absent predicate cannot have edges")
        u, v = (_label(t), _label(s)) if reverse != inverse else (_label(s), _label(t))
        active.update((u, v))
        forward.setdefault(u, set()).add(v)
        opposite.setdefault(v, set()).add(u)

    goal = rows[0][1]
    bag = tuple(s for s, _ in rows)
    free, roots = {}, []
    for x in dict.fromkeys(bag):
        if not plus and x == goal:
            free[x] = x in active
        elif not predicate_known:
            free[x] = False
        else:
            roots.append(x)

    def ordered(index):
        return {v: tuple(sorted(row)) for v, row in index.items()}

    return Batch(ordered(forward), ordered(opposite), goal, tuple(roots), bag, free, reverse)


class _Cursor:
    """The head owns its posting until the end marker or a boundary skip."""

    def __init__(self, graph, root):
        self.graph = graph
        self.root = root
        self.queue = deque([root])
        self.offset = 0
        self.arrived = set()

    def pay(self):
        row = self.graph.get(self.queue[0], ())
        if self.offset == len(row):
            self.queue.popleft()
            self.offset = 0
            return None
        v = row[self.offset]
        self.offset += 1
        if v != self.root and v not in self.arrived:
            self.queue.append(v)
        self.arrived.add(v)
        return v


def _race(batch, meeting, buy, trace=None):
    """Call buy with the prospective selected counts and prior opposite count."""
    other = _Cursor(batch.opposite, batch.goal)
    winners, closed, lengths = set(), set(), {}
    f = r = unique = edges = skips = publications = paid_roots = 0
    for root in batch.roots:
        if root in other.arrived:
            winners.add(root)
            continue
        if not other.queue:
            continue
        walk = _Cursor(batch.forward, root)
        start = f
        while walk.queue and other.queue:
            u = walk.queue[0]
            if walk.offset == 0 and u in closed:
                skips += 1
                walk.queue.popleft()
                continue

            # Every paid list starts at offset zero. The largest paid prefix
            # per vertex identifies first deliveries, including list ends.
            if walk.offset == lengths.get(u, 0):
                lengths[u] = walk.offset + 1
                unique += 1
            # Only the first delivery of a paid root increases this count.
            # That delivery must already see the updated streaming cap.
            if f == start:
                paid_roots += 1
            f += 1
            fund = buy(f, unique, r, paid_roots)
            other_u = other.queue[0] if trace is not None and fund else None
            # Both deliveries, when funded, precede the verdict. Physical
            # forward comes first even when the selected role is reverse.
            if batch.reverse and fund:
                y, x = other.pay(), walk.pay()
            else:
                x = walk.pay()
                y = other.pay() if fund else None
            r += fund
            edges += (x is not None) + (y is not None)
            if trace is not None:
                left, right = (u, x), (other_u, y) if fund else None
                physical = (right, left) if batch.reverse else (left, right)
                trace.append((root, paid_roots, unique, r, physical))
            if (x == batch.goal or y == root or
                    (meeting and (x in other.arrived or y in walk.arrived))):
                winners.add(root)
                break

        # Opposite exhaustion can leave a pending walk, even one with
        # only free skips left. No such walk can publish.
        if not walk.queue and root != batch.goal and root not in winners:
            before = len(closed)
            closed.add(root)
            closed.update(walk.arrived)
            publications += len(closed) > before
    return winners, Work(f, r, unique, edges, skips, publications, len(closed), paid_roots)


def analyze(batch, meeting, *, streaming_trace=None):
    prices, accepted = sweep(batch, meeting)
    # Count once, after identity and missing-predicate decisions. A root
    # settled later by a certificate still contributes to this batch size.
    m = len(batch.roots)
    stride = 1 + isqrt(max(0, m - 1))

    def run(buy, trace=None):
        winners, counts = _race(batch, meeting, buy, trace)
        if winners != accepted:
            raise ArithmeticError("race disagrees with full opposite traversal")
        return counts

    def product(f, u, r, paid):
        return r * (r + 1) < f * u

    def capped(f, u, r, paid):
        return product(f, u, r, paid) and (r + 1)**2 <= m * u**2

    def streaming(f, u, r, paid):
        return product(f, u, r, paid) and (r + 1)**2 <= paid * u**2

    mask = tuple(batch.free.get(x, x in accepted) for x in batch.bag)
    return Result(mask, prices,
                  paired=run(lambda f, u, r, paid: True),
                  funded=run(lambda f, u, r, paid: r < u),
                  balanced=run(lambda f, u, r, paid: r < u or r * stride < f),
                  product=run(product), capped_product=run(capped),
                  streaming_product=run(streaming, streaming_trace) if meeting else None)


def evaluate(edges, pairs, *, reverse=False, inverse=False, plus=True,
             predicate_known=True, domain=(), meeting=False):
    """Price one immutable relation and replay the input bag in its original order.

    A direct hit is an actual endpoint arrival. With meeting=True an arrival
    at a vertex already reached on the other side also proves the pivot.
    """
    if type(meeting) is not bool:
        raise ValueError("meeting must be Boolean")
    batch = prepare(edges, pairs, reverse=reverse, inverse=inverse, plus=plus,
                    predicate_known=predicate_known, domain=domain)
    return analyze(batch, meeting)
