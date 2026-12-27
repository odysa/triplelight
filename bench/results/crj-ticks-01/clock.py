"""Finite reference clock. Its caller owns FIFO traversal, cursor identity and delivery."""
from dataclasses import dataclass
from math import isqrt


class Ceiling:
    """Exact ceil(z / sqrt(n)) for integer 0 <= z <= n*Q and 32-bit n,Q."""
    __slots__ = ("n", "maximum", "scale")

    def __init__(self, n, q):
        if not (type(n) is int and type(q) is int and 2 <= n < 2**32 and 64 <= q < 2**32):
            raise ValueError("requires 2..2^32-1 copies and 64..2^32-1 ticks")
        self.n, self.maximum = n, n*q
        self.scale = 1 + isqrt((2**128-1)//n)

    def __call__(self, z):
        if type(z) is not int or not 0 <= z <= self.maximum:
            raise ValueError("ceiling operand")
        a = z*self.scale >> 64
        return a + int(self.n*a*a < z*z)


class Edge:
    """One outgoing edge and a sum at the parent. No historical interval log."""
    __slots__ = ("parent", "outgoing", "incoming", "claimed", "won")

    def __init__(self, zero=0):
        self.parent = self.claimed = None
        self.won = False
        self.incoming = self.outgoing = zero

    def attach(self, parent, amount):
        if self.parent is not None or self.claimed is not None or parent.claimed is not None:
            raise ValueError("duplicate drain or late overlap")
        self.parent, self.outgoing = parent, amount
        parent.incoming += amount

    def activate(self):
        if self.claimed is not None:
            raise ValueError("duplicate activation")
        self.claimed = self.incoming
        if self.parent is not None and self.parent.claimed is None:
            self.won = True
            self.claimed += self.outgoing
            self.parent.incoming -= self.outgoing
        return self.claimed

    def owner(self):
        """Retrospective owner of this outgoing overlap. The schedule never calls this."""
        if self.won:
            return self
        if self.parent is not None and self.parent.claimed is not None:
            return self.parent
        return None


class Position:
    __slots__ = ("role", "seen", "edge", "reserve", "clip", "paid", "closed", "mass", "scope")

    def __init__(self, role, q, scope):
        self.role, self.reserve, self.scope = role, q, scope
        self.edge = Edge()
        self.clip = False
        self.seen = self.paid = self.closed = self.mass = 0


@dataclass(slots=True, eq=False)
class Head:
    position: Position
    share: int = 0
    private: int = 0
    done: bool = False


@dataclass(frozen=True, slots=True)
class Event:
    """Bits 0 and 1 report transitions for the first and second role."""
    ticks: int
    reserves: int
    activations: int
    deliveries: int


class Clock:
    """Use expose once per new occurrence, retaining the same Head while parked."""
    def __init__(self, copies, ticks=1 << 30):
        self.up = Ceiling(copies, ticks)
        self.q = ticks
        self.threshold = self.up(copies*ticks) - ticks
        self.positions = {}
        self._scope = object()

    def expose(self, role, key):
        if type(role) is not int or role not in (0, 1):
            raise ValueError("role")
        identity = role, key
        if identity not in self.positions:
            self.positions[identity] = Position(role, self.q, self._scope)
        cell = self.positions[identity]
        if cell.seen >= self.up.n:
            raise ValueError("possible-copy cap exceeded")
        cell.seen += 1
        return Head(cell)

    def mass(self, head):
        if head.position.clip:
            return 0 if head.share > self.q - 7 else self.q
        return self.q - head.share

    def due(self, head):
        c = head.position
        if c.reserve:
            return c.reserve
        f = c.edge.claimed or 0
        target = self.up(c.mass + self.mass(head) + f)
        left = max(0, target - (f + c.closed + head.private))
        return left if c.edge.claimed is not None else min(left, self.threshold-c.paid)

    def _pay(self, head, dt):
        c = head.position
        if c.reserve:
            c.reserve -= dt
            head.share += dt
            c.clip |= head.share > self.q - 7
        else:
            head.private += dt
            c.paid += dt

    def step(self, left, right):
        pair = left, right
        if any(h.done or h.position.role != i or h.position.scope is not self._scope
               for i, h in enumerate(pair)):
            raise ValueError("closed head, wrong orientation or wrong clock")
        shared = sum(1 << i for i, h in enumerate(pair) if h.position.reserve)
        dt = min(self.due(left), self.due(right))
        for h in pair:
            self._pay(h, dt)
        if shared == 3:
            collapsed = 0 if left.position.reserve == 0 else 1
            pair[collapsed].position.edge.attach(pair[1-collapsed].position.edge, dt)
        active = closed = 0
        for i, h in enumerate(pair):
            c = h.position
            if c.edge.claimed is None and c.paid == self.threshold:
                c.edge.activate()
                active |= 1 << i
        for i, h in enumerate(pair):
            if self.due(h) == 0:
                h.done = True
                h.position.closed += h.private
                h.position.mass += self.mass(h)
                closed |= 1 << i
        if not (dt or closed):
            raise ArithmeticError("no transition")
        return Event(dt, shared, active, closed)

    def advance(self, left, right):
        while True:
            event = self.step(left, right)
            if event.deliveries:
                return event.deliveries
