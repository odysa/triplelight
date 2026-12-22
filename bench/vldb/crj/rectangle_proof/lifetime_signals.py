"""Raw private tapes realizing every directed layout instance at unit prices."""
from .lifetime_sparse import Demand, Profile


def _wing(start, size, arcs):
    """One-way signals in a rectangle with low columns and high rows."""
    m = len(arcs)
    previous = {}
    for e, (i, j) in enumerate(arcs):
        sender = start+size+e
        receiver = sender+m
        if not e or arcs[e-1][0] != i:
            yield start+i, e
        yield sender, e
        if e+1 < m and arcs[e+1][0] == i:
            yield sender, e+1
        yield sender, m+e
        if j in previous:
            yield receiver, m+previous[j]
        yield receiver, m+e
        previous[j] = e
    for j, end in previous.items():
        yield start+size+m+end, 2*m+j


def _ports(order, arcs):
    if order < 1 or any(not (0 <= u < order and 0 <= v < order) for u, v in arcs):
        raise ValueError("expected a nonempty directed graph")
    full = set(arcs) | {(v, v) for v in range(order)}
    forward = sorted((2*u+i, v) for u, v in full for i in range(2))
    backward = [(v, 2*v+i) for v in range(order) for i in range(2)]
    return forward, backward


class Signals:
    def __init__(self, order, arcs):
        self.n = order
        self.forward, self.backward = _ports(order, tuple(arcs))
        offset = 2*len(self.backward)
        low = 2*len(self.forward)
        self.left = range(offset, offset+2*order)
        self.right = range(low, low+order)
        pairs = list(_wing(offset, len(self.left), self.forward))
        pairs.extend((j, i) for i, j in _wing(low, len(self.right), self.backward))
        self.d = Demand(offset+2*order+low, low+order+offset, sorted(pairs))
        paid = {(i, self.d.rows[i][0]): pos for pos, i in enumerate(self.left)}
        paid.update({(self.d.cols[j][0], j): 2*order+pos
                     for pos, j in enumerate(self.right)})
        self.port = [paid[p] for p in self.d.positions() if p in paid]
        self.group = {name: i for i, name in enumerate(self.port)}

    def price(self):
        charges = {}
        for i, j in self.d.positions():
            a = i in self.left and self.d.rows[i][0] == j
            b = j in self.right and self.d.cols[j][0] == i
            charges[i, j] = int(a), int(b)
        blank = (0,)*len(self.d.rows), (0,)*len(self.d.cols)
        return Profile(self.d, charges, blank)

    def lift(self, order):
        return [self.group[x] for v in order for x in (2*v, 2*self.n+v, 2*v+1)]

    def factors(self):
        rows, cols = len(self.d.rows), len(self.d.cols)
        p = []
        first = 1+rows+cols
        for i in range(rows):
            x, y = 1+i, first+i
            p.append((x, y) if i in self.left else (y, x))
        for j in range(cols):
            x, y = 1+rows+j, first+rows+j
            p.append((y, x) if j in self.right else (x, y))
        left, right = [], []
        for tag, (i, j) in enumerate(self.d.positions(), first+rows+cols):
            left.append((1+i, tag))
            right.append((tag, 1+rows+j))
        return p, left, right
