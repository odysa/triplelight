"""Independent cycle partition, actual point traces and joint inversion observations."""

from itertools import permutations
from random import Random
from routes import get, pack, prepare, require


def cycles(p):
    free = [True]*len(p)
    pieces = []
    for start, available in enumerate(free):
        if available:
            x = start
            c = []
            while free[x]:
                c.append(x)
                free[x] = False
                x = p[x]
            require(x == start, "not a cycle cover")
            pieces.append(c)
    return pieces


def matching(groups, width):
    """Kuhn search over representative values. Each root starts a fresh search."""
    owner = {}
    picks = {}
    def place(i, seen):
        for value in groups[i][:width]:
            bucket = value//width
            if bucket in seen:
                continue
            seen.add(bucket)
            if bucket not in owner or place(owner[bucket], seen):
                owner[bucket] = i
                picks[i] = value
                return True
        return False
    for i in range(len(groups)):
        require(place(i, set()), "representatives")
    return sorted(picks.values())


class Lane:
    def __init__(self, p, t):
        n = len(p)
        require(sorted(p) == list(range(n)), "bijection")
        self.p, self.t = p, t
        long = [c for c in cycles(p) if len(c) > t]
        piv = matching(long, t+1) if len(long) > 1 else []
        self.pivots = set(piv)
        r = self.rotate = list(range(n))
        for i, key in enumerate(piv):
            r[piv[i-1]] = key
        self.g = [r[v] for v in p]
        self.sources, self.results = [], []
        back = {}
        for cy in cycles(self.g):
            for i in range(0, len(cy), t):
                source = cy[i:i+t]
                self.sources.append(set(source))
                self.results.append({p[j] for j in source})
                if len(cy) > t:
                    back[self.g[source[-1]]] = source[0]
        self.keys = sorted(back)
        ranked = {v: i for i, v in enumerate(self.keys)}
        links = [ranked[back[v]] for v in self.keys]
        self.packed = pack(prepare(links))
        self.lookup = ranked
        self.owner = {x: j for j, s in enumerate(self.results) for x in s}
        require(len(self.owner) == n, "target partition")
        require(len(back) <= -(-n//t), "landmark count")

    def invert(self, x, trusted):
        y = self.rotate[x]
        jump = True
        observed = {}
        for i in range(self.t):
            if jump and y in self.lookup:
                y = self.keys[get(self.packed, len(self.keys), self.lookup[y])]
                jump = False
            infer = trusted and i == self.t - 1
            z = x if infer else self.p[y]
            require(z not in observed, "duplicate scatter event")
            observed[z] = y
            if z == x:
                return observed, i + int(not infer)
            y = self.rotate[z]
        raise AssertionError("too many probes")

    def group(self, wanted, trusted=False):
        restored = {}
        calls = 0
        for x in sorted(wanted):
            if x in restored:
                continue
            pairs, reads = self.invert(x, trusted)
            calls += reads
            for y, i in pairs.items():
                if y in wanted:
                    require(y not in restored, "overlap")
                    restored[y] = i
        require(set(restored) == wanted, "incomplete inversion")
        return restored, calls

    def check(self):
        for x in range(len(self.p)):
            own = self.owner[x]
            for trusted in (False, True):
                found, reads = self.invert(x, trusted)
                require(set(found) == self.results[own], "wrong targets")
                require(set(found.values()) == self.sources[own], "wrong sources")
                require(all(self.p[v] == k for k, v in found.items()), "wrong inverse")
                require(reads == min(len(found), self.t-int(trusted)), "cost")

    def certify(self, X):
        Y = {self.rotate[x] for x in X}
        h = sum(x-1 not in X for x in X)
        require(len(Y-X) <= h and len(X-Y) <= h, "pivot run bound")
        e = sum(self.p[i] in X for i in set(range(len(self.p))) - X)
        b = sum(self.g[i] in Y for i in set(range(len(self.p))) - Y)
        require(b <= e + h, "transition bound")
        touched = {self.owner[x] for x in X}
        cost = sum(len(self.sources[j]) for j in touched)
        require(cost <= len(X) + 2 * (self.t-1) * b, "correlation")
        require(cost <= min(len(self.p), self.t * len(X)), "basic")
        require(self.group(X)[1] == cost, "batch work")
        trusted = sum(min(len(self.sources[j]), self.t-1) for j in touched)
        require(self.group(X, True)[1] == trusted, "trusted work")
        return dict(targets=len(X), segments=len(touched), checked=cost, trusted=trusted,
                    boundaries=b, displaced=e, runs=h)


def examples():
    groups = [[0, *range(30, 44)], [1, *range(15, 28), 44], [*range(2, 15), 28, 29]]
    pi = list(range(45))
    for c in groups:
        for i, v in enumerate(c):
            pi[c[i-1]] = v
    trap = Lane(pi, 14)
    trap.check()
    require(len(trap.pivots) == 3, "matching size")
    shift = Lane([(i + 15) % 210 for i in range(210)], 14)
    bad = shift.certify(set(range(15)))
    split = sum(shift.group(set(range(i, i+15)))[1] for i in range(0, 210, 15))
    require(bad["checked"] == 210 and split == 14*210, "short-cycle extremizer")
    # Two subjects, each with the same 8192 distinct objects. POS to PSO
    # transposes two rows and rotates a 14-bit slot by one position.
    dense = Lane([(i//2) + (i%2)*8192 for i in range(16384)], 14)
    slice64 = dense.certify(set(range(64, 128)))
    require(slice64["checked"] == 64*14, "repeated-label extremizer")
    cross = Lane([(i+1) % 28 for i in range(28)], 14)
    boundary = cross.certify({0, 1})
    require(boundary["checked"] == 28 and boundary["boundaries"] == 1, "tight transitions")
    return dict(representatives=sorted(trap.pivots), shift=bad, split_runs=split, dense=slice64,
                boundary=boundary)


def tests():
    lanes = subsets = 0
    for n in range(1, 7):
        for pi in permutations(range(n)):
            for t in (1, 2, 3):
                p = Lane(pi, t)
                p.check()
                lanes += 1
                if n <= 5:
                    for mask in range(1 << n):
                        p.certify({i for i in range(n) if (mask >> i) & 1})
                        subsets += 1
    rng = Random(1079)
    for n in (14, 15, 28, 29, 30, 45, 241, 513):
        for t in (13, 14):
            for _ in range(4):
                pi = list(range(n))
                rng.shuffle(pi)
                lane = Lane(pi, t)
                lane.check()
                lanes += 1
                for step in (1, 2, 13, 14, 15):
                    lane.certify(set(range(1, n, step)))
                    subsets += 1
    return dict(lanes=lanes, subset_cases=subsets, witnesses=examples())
