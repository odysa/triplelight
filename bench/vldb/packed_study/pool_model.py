"""Independent page assignment and logical copy-volume verifier for the POS pool."""
from collections import Counter
from dataclasses import dataclass, field

from output_schedule import ENTRY, POOL, capacity
from stream_certificate import require

PAGE = 512
PAGES = 496
SLOTS = 96
OVERHEAD = POOL - PAGE*PAGES


def pages(size):
    return (size + PAGE-1)//PAGE


def baseline(trace, mode):
    """Account the inserts and pairwise reversals of the original and fixed-slot writers."""
    if mode == "off":
        return dict(writer="original", inserted=sum(trace.sizes), moved=0, total=sum(trace.sizes))
    k = int(mode)
    pending = {}
    inserted = moved = 0
    for rank in trace.order():
        previous, count = pending.pop(rank, (0, 0))
        actual = previous + trace.sizes[rank]
        require(actual <= capacity(k), "fixed slot overflow")
        keep = (rank+1 < len(trace.sizes) and trace.arrival[rank] < trace.arrival[rank+1]
                and actual + trace.sizes[rank+1] <= capacity(k))
        if keep:
            pending[rank+1] = actual, count + 1
            if len(pending) > k:
                victim = max(pending, key=trace.arrival.__getitem__)
                _, n = pending.pop(victim)
                if victim == rank+1:
                    require(not count, "arriving continuation lost its slot")
                    continue
                moved += n//2 * 2 * ENTRY
        elif not count:
            continue
        else:
            moved += (count+1)//2 * 2 * ENTRY
        inserted += trace.sizes[rank]
    require(not pending, "pending baseline output")
    return dict(writer="fixed", inserted=inserted, moved=moved, total=inserted+moved)


def target(sources, size):
    """Maximize fixed pages, then minimize the start position."""
    candidates = Counter(i-j for j, i in enumerate(sources) if 0 <= i-j <= size-len(sources))
    return min(candidates, key=lambda p: (-candidates[p], p), default=0)


def swaps(sources, start):
    """Minimum exchanges via the number of nonidentity edges minus nontrivial cycles."""
    routes = {i: start+j for j, i in enumerate(sources) if i != start+j}
    cycles = 0
    seen = set()
    for i in routes:
        here = set()
        while i in routes and i not in seen:
            here.add(i)
            seen.add(i)
            i = routes[i]
        cycles += int(i in here)
    return len(routes) - cycles


class Store:
    """Flat page labels and Python lists avoid the writer's linked-list implementation."""
    def __init__(self, n):
        self.free = list(reversed(range(n)))
        self.occupied = list(range(n))
        self.inserted = self.granted = self.exchanges = self.still = 0

    def grow(self, chain, before, after):
        require(len(chain) == pages(before), "wrong retained width")
        for _ in range(pages(after) - pages(before)):
            chain.append(self.free.pop())
            self.granted += 1
        self.inserted += after - before

    def release(self, chain):
        source = [self.occupied.index(p) for p in chain]
        first = target(source, len(self.occupied))
        cost = swaps(source, first)
        before = self.exchanges
        for i, wanted in enumerate(chain, first):
            j = self.occupied.index(wanted)
            if i != j:
                self.occupied[i], self.occupied[j] = wanted, self.occupied[i]
                self.exchanges += 1
        require(self.exchanges - before == cost, "nonminimal fixed-start permutation")
        self.still += int(not cost)
        self.free.extend(chain)

    def copies(self):
        require(len(self.free) == len(set(self.occupied)) and set(self.free) == set(self.occupied),
                "leaked page")
        moved = self.exchanges * 2 * PAGE
        return dict(inserted=self.inserted, swaps=self.exchanges, moved=moved,
                    stationary=self.still, total=self.inserted + moved)


@dataclass
class Run:
    body: int = 0
    directory: int = 0
    payload: list = field(default_factory=list)
    entries: list = field(default_factory=list)

    def used(self):
        return len(self.payload) + len(self.entries)

    def needed(self, width):
        return pages(self.body + width - ENTRY) + pages(self.directory + ENTRY)

    def extend(self, store, width):
        require(width > ENTRY, "missing payload")
        store.grow(self.payload, self.body, self.body + width - ENTRY)
        store.grow(self.entries, self.directory, self.directory + ENTRY)
        self.body += width - ENTRY
        self.directory += ENTRY

    def write(self, store):
        store.release(self.payload)
        store.release(self.entries)


def pooled(trace, n=PAGES, limit=SLOTS, *, store=None):
    """The pending map is keyed by the rank that could extend a waiting prefix."""
    pending = {}
    store = Store(n) if store is None else store
    arrivals = trace.arrival
    released = oversized = pressure = direct = peak = active = 0
    for i in trace.order():
        terminal = i+1 == len(arrivals) or arrivals[i+1] < arrivals[i]
        width = trace.sizes[i]
        require(Run().needed(width) <= n, "one frame exceeds the arena")
        while True:
            if i not in pending and terminal:
                direct += 1
                break
            run = pending.get(i, Run())
            required = run.needed(width)
            if required > n:
                pending.pop(i).write(store)
                oversized += 1
                released += 1
            elif (required > run.used() + len(store.free) or
                  len(pending) == limit and i not in pending):
                victim = max(pending, key=lambda j: (pending[j].used(), arrivals[j]))
                pending.pop(victim).write(store)
                pressure += 1
                released += 1
            else:
                pending.pop(i, None)
                run.extend(store, width)
                peak = max(peak, n - len(store.free))
                if terminal:
                    run.write(store)
                    released += 1
                else:
                    pending[i+1] = run
                    active = max(active, len(pending))
                break
    require(not pending, "unclosed runs")
    summary = dict(runs=released+direct, direct=direct, oversized=oversized,
                   pressure=pressure, inserted=store.inserted, granted=store.granted,
                   peak_pages=peak, peak_active=active)
    copies = store.copies()
    require(copies["swaps"] <= store.granted and
            PAGE*store.granted <= store.inserted + 2*(PAGE-1)*released and
            copies["total"] <= 3*store.inserted + 4*(PAGE-1)*released,
            "copy bound violated")
    return summary, copies
