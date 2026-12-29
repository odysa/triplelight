"""Four-part support and implicit wedge passes. An edge bit of one means head at even."""
from collections import defaultdict
from functools import cmp_to_key


class Support:
    def __init__(self, rows):
        self.m = len(rows)
        self.groups = defaultdict(lambda: ([], []))
        self.ends = []
        for e, (i, x, y) in enumerate(rows):
            u, v = (i, x), ((i+1) % 4, y)
            self.groups[u][1].append(e)
            self.groups[v][0].append(e)
            self.ends.append(((v, 0), (u, 1)) if i % 2 else ((u, 1), (v, 0)))
        self.degrees = [(len(self.groups[u][1-i]), len(self.groups[v][1-j]))
                        for (u,i), (v,j) in self.ends]
        self.even_mass = sum(len(left)*len(right)
                             for (i,_), (left,right) in self.groups.items() if i % 2 == 0)

    def score(self, bits):
        total = 0
        for (i,_), (left,right) in self.groups.items():
            a = sum(bits[e] == i % 2 for e in left)
            b = sum(bits[e] == i % 2 for e in right)
            total += len(left)*len(right) - a*b
        return total

    def threshold(self, n, den, trim=0):
        """Sweep actual common thresholds. Return score, chosen bits, tie-resolved assignments."""
        m = self.m
        if isinstance(den, int):
            order = sorted(range(m), key=n.__getitem__)
            d = [den]*m
        else:
            d = den
            order = sorted(range(m), key=cmp_to_key(lambda i,j: n[i]*d[j]-n[j]*d[i]))
        lo, hi, base = (1, trim-1, trim) if trim else (0, 1, 1)
        prev, denom = 0, 1
        even, odd = [0]*m, [0]*m
        seen = {v: [0,0] for v in self.groups}
        score = self.even_mass
        best = None
        for rank, e in enumerate(order):
            # Only open intervals between entire tied groups carry probability.
            if (prev*d[e] < n[e]*denom and lo*d[e] < n[e]*base and
                    prev*base < hi*denom and (best is None or score < best[0])):
                best = score, rank
            (u, i), (v, j) = self.ends[e]
            even[e] = seen[u][1-i]
            odd[e] = self.degrees[e][1]-seen[v][1-j]
            score += odd[e]-even[e]
            seen[u][i] += 1
            seen[v][j] += 1
            prev, denom = n[e], d[e]
        if prev*base < hi*denom and (best is None or score < best[0]):
            best = score, m
        value, split = best
        bits = [1]*m
        for k in range(split):
            bits[order[k]] = 0
        return value, bits, even, odd

    def smooth(self, p, length, H):
        """Endpoint assignment masses with common denominator 2*length."""
        v = [H*t for t in p]
        even, odd = [0]*self.m, [0]*self.m
        for (part,_), sides in self.groups.items():
            sign = -1 if part % 2 else 1
            dest = odd if part % 2 else even
            left, right = (sorted(indices, key=v.__getitem__) for indices in sides)
            for source, neighbors in ((left,right), (right,left)):
                lo = hi = subtotal = 0
                size = len(neighbors)
                for e in source:
                    x = v[e]
                    while hi < size and v[neighbors[hi]] < x+length:
                        subtotal += v[neighbors[hi]]
                        hi += 1
                    while lo < hi and v[neighbors[lo]] <= x-length:
                        subtotal -= v[neighbors[lo]]
                        lo += 1
                    clipped = (lo+hi-size)*length + (hi-lo)*x - subtotal
                    dest[e] = size*length + sign*clipped
        return even, odd
