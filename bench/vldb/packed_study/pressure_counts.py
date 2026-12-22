"""Audit native planner traffic with explicit region predicates rather than byte skip arithmetic."""
from pressure import Counts, actual, require, select


class Trace:
    def __init__(self, axis, demand, held, cap):
        i, j = demand
        self.axis = axis
        self.interval = (i, max(i, min(j, held[0])), max(i, min(j, held[1])), j)
        self.cap = min(cap, axis[j]-axis[i])
        self.stats = dict(probes=0, trials=0, jumps=0, refused=0)

    def width(self, i, j):
        return self.axis[j] - self.axis[i]

    def advance(self, i, stop, q, table):
        self.stats["jumps"] += 1
        _, a, b, _ = self.interval
        if not table:
            stop = min([stop] + [x for x in (a,b) if x > i])
        elif table == 32 and i < a:
            stop = min(stop,b)
        lo = i
        while lo < stop:
            self.stats["probes"] += 1
            mid = (lo + stop + 1) // 2
            read = actual(self.axis, self.interval, i, mid)
            if self.width(i, mid) <= self.cap and read.temporary <= q and read.table <= table:
                lo = mid
            else:
                stop = mid - 1
        return lo

    def groups(self, i, stop, q, table, limit=None):
        count = 0
        high = 0
        while i < stop:
            after = self.advance(i, stop, q, table)
            count += 1
            if after == i or (limit is not None and count > limit):
                return None
            high = max(high, self.width(i, after))
            i = after
        return count, high

    def trial(self, q, table, limit, desc):
        self.stats["trials"] += 1
        i, a, b, j = self.interval
        numbers = []
        for l, r in ((i,j), (i,a), (a,b), (b,j), (a,j), (i,b)):
            run = self.groups(l, r, q, table, limit)
            if run is None:
                return False
            numbers.append(run[0])
            if len(numbers) == 4 and sum(numbers[1:]) <= (limit or numbers[0]):
                return True
        m, left, kept, right, end, start = numbers
        quote = Counts(left, kept, right, start, end, m)
        return select(quote, limit or m).descriptors <= desc

    def opening(self, plan, calls, maximum):
        i, a, b, j = self.interval
        require(self.trial(self.cap,48,None,4), "invalid unconstrained price")
        for table in (0,32,48):
            if table > 16*maximum:
                continue
            lo = (self.width(i,a) + self.width(b,j) + calls-1)//calls
            hi = self.cap
            if self.trial(hi,table,calls,maximum):
                while lo < hi:
                    mid = (lo+hi)//2
                    if self.trial(mid,table,calls,maximum):
                        hi = mid
                    else:
                        lo = mid+1
        if not plan["fits"]:
            self.stats["refused"] = 1
            return
        _, _, _, table, temporary, align = plan["plan"]
        cuts = {"both": (a,b,j), "left": (a,j), "right": (b,j), "none": (j,)}
        for expected in plan["boundaries"]:
            stop = next(x for x in cuts[align] if x > i)
            i = self.advance(i,stop,temporary,table)
            require(i == expected, "execution jump disagrees with the source plan")
        require(i == j, "uncovered execution suffix")

    def replay_price(self, q):
        self.stats["trials"] += 1
        i,a,b,j = self.interval
        calls = largest = lower = 0
        for left, right in ((i,a), (b,j)):
            if left == right:
                continue
            amount = self.width(left,right)
            result = (1,amount) if amount <= q else self.groups(left,right,q,48)
            if result is None:
                return None
            n, peak = result
            calls += n
            largest = max(largest,peak)
            lower = max(lower,(amount+n-1)//n)
        return calls, largest, lower

    def replay(self, fixed):
        calls, hi, lo = self.replay_price(self.cap)
        if not fixed:
            while lo < hi:
                mid = (lo+hi)//2
                test = self.replay_price(mid)
                if test is not None and test[0] == calls:
                    hi = mid
                else:
                    lo = mid + 1
        return hi
