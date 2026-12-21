"""Independent set-based page grants and stalled-prefix fragmentation witnesses."""
from check_vector import Scatter
from output_schedule import ENTRY, Trace
from output_trial import EXTENTS
from pool_model import PAGE, PAGES, SLOTS, pages, pooled
from stream_certificate import require


class Aligned(Scatter):
    """Choose physical labels by explicit interval membership, with no bit masks."""
    def __init__(self, mode, n=PAGES):
        super().__init__("adjacent", n)
        require(mode in EXTENTS, "unknown extent mode")
        self.mode = mode
        self.free = set(self.free)

    def choose(self, chain):
        if chain and chain[-1]+1 in self.free:
            return chain[-1]+1
        if self.mode != "first" and (self.mode != "deferred" or chain):
            for width in (8, 4, 2):
                for i in range(0, len(self.occupied)-width+1, width):
                    if i in self.free and all(x in self.free for x in range(i+1, i+width)):
                        return i
        return min(self.free)

    def grow(self, chain, before, after):
        require(len(chain) == pages(before), "invalid extent length")
        for _ in range(pages(after) - pages(before)):
            page = self.choose(chain)
            self.free.remove(page)
            chain.append(page)
            self.granted += 1
        self.inserted += after-before

    def recycle(self, chain):
        require(self.free.isdisjoint(chain), "returning unallocated pages")
        self.free.update(chain)


def stalled(blockers, prefix=1):
    """Only the last frame of each short chain completes after the long one."""
    require(0 <= blockers < SLOTS and prefix in (1, 2), "invalid chain pressure")
    available = PAGES-blockers*(prefix+pages(ENTRY*prefix))
    long = available*PAGE//(PAGE+ENTRY)
    ranks = range(long, long + blockers*(prefix+1), prefix+1)
    order = [0, *(i+j for i in ranks for j in range(prefix)),
             *range(1, long), *(i+prefix for i in ranks)]
    times = [0]*len(order)
    for t, i in enumerate(order):
        times[i] = t
    return long, Trace(tuple(times), (PAGE+ENTRY,)*len(order))


def adversaries():
    cases = {}
    for depth in (1, 2):
        for short in range(SLOTS):
            long, trace = stalled(short, depth)
            record = dict(prefix=depth, blockers=short, long=long)
            for mode in EXTENTS:
                store = Aligned(mode)
                plan, _ = pooled(trace, store=store)
                require(not plan["oversized"] and not plan["pressure"] and
                        plan["runs"] == short+1 and not plan["direct"],
                        "a pressure cut confounded the adversary")
                record[mode] = dict(views=store.segments, longest=store.longest,
                                    batches=store.requests, extra=store.requests-store.still)
            cases[f"{depth}/{short}"] = record
    return cases
