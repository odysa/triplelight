"""Model paired output calls with a byte cap and bounded pending continuations."""
from dataclasses import dataclass
from itertools import pairwise

POOL = 256 << 10
ENTRY = 36
SLOTS = (1, 2, 4, 8, 16, 32)


def capacity(k):
    """Reserve 64 bytes per track for the queue, free list and run metadata."""
    if k not in SLOTS:
        raise ValueError("invalid buffer count")
    return POOL // k - 64


@dataclass(frozen=True)
class Trace:
    arrival: tuple
    sizes: tuple

    def __post_init__(self):
        if sorted(self.arrival) != list(range(len(self.sizes))) or any(x <= 0 for x in self.sizes):
            raise ValueError("invalid completion schedule")

    def order(self):
        return sorted(range(len(self.sizes)), key=self.arrival.__getitem__)

    def edges(self):
        return {i for i, (a, b) in enumerate(pairwise(self.arrival)) if a < b}

    def chunks(self, room):
        """Mandatory adjacencies lost by longest-prefix unbounded-track packing."""
        cuts = set()
        used = 0
        for i, size in enumerate(self.sizes):
            if size > room:
                raise ValueError("frame larger than capacity")
            if i and self.arrival[i - 1] > self.arrival[i]:
                used = 0
            if used + size > room:
                cuts.add(i - 1)
                used = 0
            used += size
        return cuts

    def original(self):
        """The measured sequential writer uses disjoint payload and directory caps."""
        previous = None
        body = entries = runs = 0
        for i in self.order():
            n = self.sizes[i] - ENTRY
            if (previous != i or body + n > POOL*3//4 or entries + ENTRY > POOL//4):
                runs += 1
                body = entries = 0
            previous = i + 1
            body += n
            entries += ENTRY
        return runs

    def valid(self, selected, k, cap):
        """Independently check both slot pressure and every emitted run length."""
        if not selected <= self.edges():
            return False
        depth = [0] * (len(self.sizes) + 1)
        for i in selected:
            depth[self.arrival[i]] += 1
            depth[self.arrival[i + 1]] -= 1
        live = used = 0
        for i, size in enumerate(self.sizes):
            live += depth[i]
            used = size + (used if i - 1 in selected else 0)
            if live > k or used > cap:
                return False
        return True

    def place(self, k, cap, policy):
        allowed = self.edges()
        if policy == "static":
            allowed -= self.chunks(cap)
        active = {}
        saved = set()
        suppressed = set()
        for i in self.order():
            used = active.pop(i, 0)
            if used:
                saved.add(i-1)
            used += self.sizes[i]
            if used > cap:
                raise ValueError("overflow")
            if i not in allowed:
                continue
            if used + self.sizes[i + 1] > cap:
                suppressed.add(i)
                continue
            active[i+1] = used
            if len(active) > k:
                if policy == "recent":
                    victim = min(active, key=lambda j: self.arrival[j-1])
                elif policy in ("static", "deadline"):
                    victim = max(active, key=self.arrival.__getitem__)
                else:
                    raise ValueError("unsupported policy")
                del active[victim]
        if active or not self.valid(saved, k, cap):
            raise ValueError("invalid scheduled writes")
        return len(self.sizes)-len(saved), len(suppressed)

    def compare(self, k, cap):
        baseline = len(self.sizes)-len(self.edges())
        full = baseline + len(self.chunks(cap))
        tracks = self.place(k, sum(self.sizes), "deadline")[0]
        dynamic, cuts = self.place(k, cap, "deadline")
        fixed = self.place(k, cap, "static")[0]
        recent = self.place(k, cap, "recent")[0]
        lower = max(full, tracks)
        upper = min(dynamic, fixed, recent)
        if not (lower <= upper and cuts <= full - baseline and
                dynamic <= tracks + cuts <= 2*lower - baseline and
                fixed <= tracks + full - baseline):
            raise ValueError("invalid buffer certificate")
        return dict(mandatory=baseline, capacity=full, pressure=tracks, lower=lower,
                    dynamic=dynamic, fixed=fixed, recent=recent, cuts=cuts, upper=upper)


def brute(trace, k, cap, limited=False):
    """Enumerate every forward cut set. Only used on tiny traces."""
    edges = sorted(trace.edges() - (trace.chunks(cap) if limited else set()))
    best = None
    for mask in range(1<<len(edges)):
        saved = {x for i, x in enumerate(edges) if mask >> i & 1}
        n = len(trace.sizes) - len(saved)
        if (best is None or n < best) and trace.valid(saved, k, cap):
            best = n
    return best
