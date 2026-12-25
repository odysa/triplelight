"""Exact exposed costs for consecutive queries that add one OPTIONAL branch."""

from dataclasses import dataclass
from fractions import Fraction
from itertools import product


def require(ok):
    if not ok:
        raise ValueError("inconsistent branch observations")


def turn(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def hull(points):
    """Return counterclockwise boundary vertices, dropping collinear interior points."""
    ordered = sorted(set(points))
    if len(ordered) <= 1:
        return ordered

    def walk(sequence):
        chain = []
        for p in sequence:
            while len(chain) > 1 and turn(chain[-2], chain[-1], p) <= 0:
                chain.pop()
            chain.append(p)
        return chain[:-1]

    return walk(ordered) + walk(reversed(ordered))


def contains(vertices, point):
    """Membership is necessary. Interior lattice points need not all be feasible."""
    return hull([*vertices, point]) == vertices


@dataclass(frozen=True)
class Profile:
    short: tuple
    long: tuple
    edges: int
    owners: int

    def __post_init__(self):
        n = len(self.short)
        require(n > 0 and n.bit_count() == 1 and len(self.long) == 2 * n)
        require(all(type(v) is int and v >= 0 for v in (*self.short, *self.long, self.edges, self.owners)))
        require(self.owners <= self.edges and bool(self.owners) == bool(self.edges))
        for key, a in enumerate(self.short):
            present = a - self.long[key]
            extended = self.long[key + n]
            require(0 <= present <= extended and bool(present) == bool(extended))

    def parts(self):
        """Each tuple gives multiplicity, greatest initial weight and continuation endpoints."""
        n = len(self.short)
        k = n.bit_length() - 1
        global_size = max(1, self.edges)
        excess = self.edges - self.owners
        for i, a in enumerate(self.short):
            s = i.bit_count()
            scale = global_size ** (k - s)
            highest = (excess + 1) ** s
            missing = self.long[i]
            active = a - missing
            if missing:
                yield scale * missing, highest, global_size, global_size
            if active:
                if active > 1:
                    yield scale * (active - 1), highest, 1, 1 + excess
                final_degree = self.long[i + n] - active + 1
                yield scale, highest, final_degree, final_degree + excess

    def support(self, c, d):
        """Exact maximum of c times the shorter count plus d times the longer."""
        def best(weight, low, high):
            value = c + d * (high if d >= 0 else low)
            return max(value, weight * value)

        return sum(n * best(weight, low, high) for n, weight, low, high in self.parts())

    def vertices(self):
        points = [(0, 0)]
        for n, weight, low, high in self.parts():
            points = hull((x + n * z, y + n * z * t) for (x, y), z, t
                          in product(points, (1, weight), (low, high)))
        return points

    def bounds(self):
        points = self.vertices()
        ratios = [Fraction(y, x) for x, y in points if x]
        return dict(short=[-self.support(-1, 0), self.support(1, 0)],
                    long=[-self.support(0, -1), self.support(0, 1)],
                    ratio=[str(min(ratios)), str(max(ratios))] if ratios else [],
                    vertices=points)
