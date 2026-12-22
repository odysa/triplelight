"""Sweep one hidden queue while the other queues advance or rewind in input order."""


class Minimum:
    """Range add and directional search for the nearest affordable leaf."""

    def __init__(self, values):
        size = self.size = 1 << (len(values)-1).bit_length()
        self.tree = [0]*size + list(values) + [float("inf")]*(size-len(values))
        self.lazy = [0]*size
        for v in reversed(range(1, size)):
            self.tree[v] = min(self.tree[v*2], self.tree[v*2+1])

    def add(self, left, right, delta, v=1, a=0, b=None):
        """Shift [left,right). Parent minima include the lazy offset once."""
        if b is None:
            b = self.size
        if not delta or right <= a or b <= left:
            return
        if left <= a and b <= right:
            self.tree[v] += delta
            if v < self.size:
                self.lazy[v] += delta
            return
        mid = (a+b)//2
        self.add(left, right, delta, 2*v, a, mid)
        self.add(left, right, delta, 2*v+1, mid, b)
        self.tree[v] = self.lazy[v] + min(self.tree[2*v], self.tree[2*v+1])

    def find(self, left, right, limit, last, v=1, a=0, b=None):
        """First or last position in [left,right) priced at most limit. Return −1 on failure."""
        if b is None:
            b = self.size
        if right <= a or b <= left or self.tree[v] > limit:
            return -1
        if b == a+1:
            return a
        mid = (a+b)//2
        limit -= self.lazy[v]
        children = ((2*v, a, mid), (2*v+1, mid, b))
        for child in reversed(children) if last else children:
            result = self.find(left, right, limit, last, *child)
            if result >= 0:
                return result
        return -1


class Ports:
    """Settled prices for vertical cuts and negated edge prices for horizontal cuts."""

    def __init__(self, model, cap):
        self.model, self.cap = model, cap
        self.active = [0]*len(model.costs)
        self.remaining = model.need.copy()
        self.low = Minimum(model.cost)
        self.blocked = Minimum([-v for v in model.barrier])
        self.stop = len(model.cost)

    def cross(self, event, step):
        """Move one projected queue by step ∈ {−1,1}. Update the two hidden-axis profiles."""
        self.cap -= step*event.change
        for label in event.opens:
            was_open = self.active[label] > 0
            self.active[label] += step
            if was_open != (self.active[label] > 0):
                until, _ = self.model.hidden[label]
                price = step*self.model.costs[label][0]
                self.low.add(0, until, price)
                self.blocked.add(0, until, -price)
        for label in event.closes:
            was_closed = self.remaining[label] == 0
            self.remaining[label] -= step
            if was_closed != (self.remaining[label] == 0):
                _, last = self.model.hidden[label]
                refund = step*self.model.costs[label][1]
                self.low.add(last, self.stop, -refund)
                delayed = int(self.model.hold and last > 0)
                self.blocked.add(last+delayed, self.stop, refund)

    def vertical(self, event, through):
        """Bill every live object at a simultaneous last use before its refund."""
        if not self.model.hold:
            return self.low.find(0, through+1, self.cap-event.scratch, True)
        changes = []
        for label in event.closes:
            if not self.remaining[label]:
                start = self.model.hidden[label][1]
                amount = self.model.costs[label][1]
                self.low.add(start, self.stop, amount)
                changes.append((start, amount))
        cut = self.low.find(0, through+1, self.cap-event.scratch, True)
        for start, amount in changes:
            self.low.add(start, self.stop, -amount)
        return cut

    def horizontal(self, start):
        """Walk until the first strictly unaffordable edge. Prices and thresholds are integers."""
        blocked = self.blocked.find(start+1, self.stop, -self.cap-1, False)
        return (blocked if blocked != -1 else self.stop)-1
