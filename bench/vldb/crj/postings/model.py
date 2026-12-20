"""Pay once per oriented adjacency cell, retaining each root's own BFS state."""
from dataclasses import dataclass, field

from ..oracle.graph import Cursor, LimitExceeded
from ..oracle.replay import verdict


@dataclass(frozen=True)
class Prices:
    """Optional counterfactuals. At width one the key is exactly the physical resume tuple."""

    width: int = 1
    price: object = None

    def __post_init__(self):
        if type(self.width) is not int or self.width < 1:
            raise ValueError("positive integer page width required")

    def key(self, role, cursor, previous):
        v = cursor.pending[0]
        return role, v, previous if self.width == 1 else cursor.offset // self.width

    def cost(self, key):
        value = self.price(key) if self.price is not None else 1
        if type(value) is not int or not 0 < value < 1 << 64:
            raise ValueError("expected positive u64 cost known before reading")
        return value


@dataclass
class Run:
    answers: dict = field(default_factory=dict)
    lengths: dict = field(default_factory=dict)
    events: int = 0
    edges: int = 0
    reused: int = 0
    reused_edges: int = 0
    rounds: int = 0
    paid: int = 0
    dual: int = 0

    def stats(self):
        return dict(events=self.events, edges=self.edges, reused=self.reused, reused_edges=self.reused_edges,
                    items=self.events - self.reused, edge_items=self.edges - self.reused_edges,
                    rounds=self.rounds, paid=self.paid, dual=self.dual)


def run(graph, demands, plus, inverse, *, meeting, advance, prices=Prices(), audit=None, limit=2_000_000):
    """Run a batch in first-distinct order. Reading from a purchased key costs zero."""
    result = Run()
    for s, t in demands:
        answer = graph.free(s, t, plus)
        if answer is not None:
            result.answers[s, t] = answer
            if audit:
                audit.zero(s, t, answer)

    bought, residual = set(), {}
    forward, reverse = graph.orient(inverse)
    roots = {}
    for s, t in demands:
        if (s, t) in result.answers:
            continue
        for role, v, adjacency in (("f", s, forward), ("r", t, reverse)):
            if (role, v) not in roots:
                stream = Cursor(v, adjacency)
                stream.previous = None
                roots[role, v] = stream
        f, r = roots["f", s], roots["r", t]
        met = meeting and not f.arrived.isdisjoint(r.arrived)
        while (proof := verdict(f, r, met)) is None:
            a, b = prices.key("f", f, f.previous), prices.key("r", r, r.previous)
            if advance and a not in bought and b not in bought:
                # Only a blocked pair raises a dual edge. With unit costs
                # both endpoints saturate and must be delivered in this round.
                result.rounds += 1
                x = residual.setdefault(a, prices.cost(a))
                y = residual.setdefault(b, prices.cost(b))
                delta = min(x, y)
                result.dual += delta
                residual[a], residual[b] = x - delta, y - delta
            elif not advance:
                result.rounds += 1
            for role, cursor, peer, key in (("f", f, r, a), ("r", r, f, b)):
                cached = key in bought
                if not cached:
                    if advance and residual.get(key, 1):
                        continue
                    bought.add(key)
                    result.paid += prices.cost(key)
                if result.events == limit:
                    raise LimitExceeded("online_events")
                # Even a hit advances this root by one deterministic event.
                # The immutable graph supplies its value in independent replay.
                value = cursor.previous = cursor.step()
                result.events += 1
                result.edges += value is not None
                if cached:
                    result.reused += 1
                    result.reused_edges += value is not None
                if meeting and value is not None and peer.seen(value):
                    met = True
                if audit:
                    audit.event(result.rounds, s, t, role, cursor, value)
        result.answers[s, t] = proof[1]
        if audit:
            audit.decide(result.rounds, s, t, proof)
    result.lengths = {key: cur.length for key, cur in roots.items()}
    if result.events != sum(result.lengths.values()) or len(bought) != result.events - result.reused:
        raise ArithmeticError("event counters disagree with prefixes")
    if advance and not result.dual <= result.paid <= 2 * result.dual:
        raise ArithmeticError("invalid dual charge")
    if audit:
        audit.finish()
    return result
