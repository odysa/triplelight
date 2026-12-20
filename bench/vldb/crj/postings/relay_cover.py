"""Streaming primal-dual reference for explicit propagation. No endpoint product."""
from dataclasses import dataclass

from ..oracle.graph import Cursor, LimitExceeded
from ..oracle.replay import verdict


@dataclass
class Charges:
    requests: int = 0
    positive: int = 0
    relayed: int = 0
    guarded: int = 0
    events: int = 0
    cost: int = 0
    rounds: int = 0
    dual: int = 0
    bids: int = 0
    width: int = 0


class Prefix(Cursor):
    def __init__(self, role, root, adjacency):
        super().__init__(root, adjacency)
        self.role = role
        self.contacts = set()
        self.price = self.remaining = 0

    def token(self):
        return self.role, self.root, self.length+1

    def quote(self, tariff):
        if not self.remaining:
            price = 1 if tariff is None else tariff(*self.token())
            if type(price) is not int or price <= 0:
                raise ValueError("expected a positive integer event cost")
            self.price = self.remaining = price
        return self.remaining

    def bid(self, delta, stats, domain, rule):
        self.remaining -= delta
        if self.remaining:
            return
        stats.events += 1
        stats.cost += self.price
        value = self.step()
        if rule == "head" and value is None and self.pending:
            if self.pending[0] in domain:
                self.contacts.add(self.pending[0])
        elif rule == "arrival" and value is not None and value != self.root and value in domain:
            self.contacts.add(value)
        return value


def _axis(root, goal, roles, guards, live):
    live.add(root)
    for v in root.contacts:
        other = roles[v]
        if goal in other.arrived:
            return "relay", True
        if not other.done:
            live.add(other)
    if guards:
        uncovered = set(root.pending)
        for other in roles.values():
            if other is root or other.seen(goal):
                continue
            if not other.done:
                # No current contact required. A future guard may first
                # discover a pending vertex after several more steps.
                live.add(other)
            else:
                uncovered.discard(other.root)
                uncovered.difference_update(other.arrived)
                if not uncovered:
                    return "union", False
    return None


def cover(graph, requests, plus, inverse, domains, *, contact="arrival", guards=False,
          meeting=True, tariff=None, answer=None, charge=None, limit=2_000_000):
    """Consume pairs once. Only the two role domains are required in advance."""
    if contact not in ("head", "arrival", "none"):
        raise ValueError("expected head, arrival or none")
    if type(limit) is not int or limit < 0:
        raise ValueError("expected a nonnegative integer event cap")
    fwd, rev = ({v: Prefix(role, v, adj) for v in vertices}
                for role, adj, vertices in zip("fr", graph.orient(inverse), domains, strict=True))
    stats = Charges()
    for s, t in requests:
        stats.requests += 1
        value = graph.free(s, t, plus)
        if value is None:
            if s not in fwd or t not in rev:
                raise ValueError("nonfree demand outside the declared role domains")
            f, r = fwd[s], rev[t]
            met = meeting and not f.arrived.isdisjoint(r.arrived)
            while True:
                live = set()
                decided = (verdict(f, r, met) or _axis(f, t, fwd, guards, live)
                           or _axis(r, s, rev, guards, live))
                if decided is not None:
                    method, value = decided
                    stats.relayed += method == "relay"
                    stats.guarded += method == "union"
                    break
                delta = min(cursor.quote(tariff) for cursor in live)
                if stats.events + sum(c.remaining == delta for c in live) > limit:
                    raise LimitExceeded("cover_events")
                if charge is not None:
                    charge(delta, tuple(sorted(c.token() for c in live)))
                stats.rounds += 1
                stats.dual += delta
                stats.width = max(stats.width, len(live))
                stats.bids += delta*len(live)
                for cursor in live:
                    v = cursor.bid(delta, stats, fwd if cursor.role == "f" else rev, contact)
                    if meeting and v is not None:
                        if (cursor is f and v in r.arrived) or (cursor is r and v in f.arrived):
                            met = True
        stats.positive += value
        if answer is not None:
            answer(s, t, value)
    if not stats.cost <= stats.bids <= stats.width*stats.dual:
        raise ArithmeticError("invalid covering charges")
    return stats
