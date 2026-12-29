"""Small matching oracle and a compact certificate checker for the orientation objective."""

from collections import Counter
from itertools import product
from incidence import require


def incident(ring, vertex, sign):
    return [(u, vertex) if sign == 0 else (vertex, u) for u in ring.adj[vertex][sign]]


def certificate(ring, charges, scale=1):
    """Check all subset inequalities by sorted prefixes. Returns the scaled lower bound."""
    require(type(scale) is int and scale > 0 and set(charges) <= set(ring.arcs), "domain")
    require(all(type(t) is int and t >= 0 for t in charges.values()), "charge")
    for u in ring.adj:
        left, right = [sorted((charges.get(e, 0) for e in incident(ring, u, side)),
                              reverse=True) for side in range(2)]
        a, b = len(left), len(right)
        i_sum = j_sum = j = 0
        for i in range(a+1):
            if i:
                i_sum += left[i-1]
            while j < b and right[j] > scale*(a-i):
                j_sum += right[j]
                j += 1
            require(i_sum+j_sum <= scale*(i*b+(a-i)*j), "overcharged wedge grid")
    return sum(charges.values())


def matching(ring):
    """Only for tiny supports. Materialize every typed wedge and every conflict."""
    require(len(ring.arcs) <= 24, "explicit matching is a tiny oracle")
    parity = ([], [])
    for u in ring.adj:
        for pair in product(incident(ring, u, 0), incident(ring, u, 1)):
            parity[u[0] % 2].append(frozenset(pair))
    conflict = {a: [b for b in parity[1] if a & b] for a in parity[0]}
    owner = {}

    def augment(a, seen):
        for b in conflict[a]:
            if b in seen:
                continue
            seen.add(b)
            if b not in owner or augment(owner[b], seen):
                owner[b] = a
                return True
        return False

    for a in parity[0]:
        augment(a, set())
    charges = Counter(next(iter(a & b)) for b,a in owner.items())
    require(certificate(ring, charges) == len(owner), "matching certificate")
    return len(owner)
