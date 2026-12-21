"""Register rollback-safe spill sizing by explicit reachability on all capacities."""
from functools import lru_cache
from heapq import heappop, heappush

from . import contraction as prior
from .contraction import CAP, TOTAL, files, next_step, reader, ring, staged_peak

HEADER = (*prior.HEADER, "admitted", "first_request")
BASIC = ("single", "single_credit", "double", "double_credit")
FAULTS = ("fail_rows_first", "fail_tags_first", "fail_rows_second", "fail_tags_second")
FRESH = (
    ("via", 185, 399, (0, 249, 252, 300, 303)),
    ("jump", 185, 500, (63, 64, 70, 71, 84, 85)),
    ("risk", 256, 513, (1, 15, 16, 29, 30, 36, 37, 51, 52)),
    ("small", 185, 2, (0, 660, 664, 696, 700)),
    ("tiny", 1, 1, (1,)),
)


def scenarios():
    for profile, cases in prior.cohorts():
        for case in cases:
            yield profile, *case, BASIC
    for profile, n, early, tails in FRESH:
        extra = {"via": FAULTS, "risk": ("unguarded", "unguarded_fail"),
                 "small": ("uncapped",)}.get(profile, ())
        for late in tails:
            yield profile, n, early, late, ("prior", *BASIC, *extra)


def peak(m, a, c, credit, payload=24, headers=48):
    p = payload+headers
    overlap = headers*(a+c)+payload*(m if credit else a)
    return max(p*a, overlap, p*c)


def paths(start, valid, edge, limit=None):
    """Minimum hops, then minimum aggregate new headers to each capacity.

    At any source the successors are an initial prefix of the sorted
    remaining nodes. Explore the full graph without any bound on path
    length unless the ablation asks for one. The first predecessor to
    discover y has the least (depth, sum, path) label and all arrivals
    add the same (1, y), so no distance improvement can follow.
    """
    remaining = sorted((x for x in valid if x != start), reverse=True)
    queue = [(0, 0, (), start)]
    while queue:
        depth, total, path, x = heappop(queue)
        yield x, path
        if depth == limit:
            continue
        while remaining and edge(x, remaining[-1]):
            y = remaining.pop()
            heappush(queue, (depth+1, total+y, (*path,y), y))


def solve(start, domain, gain, edge, safe=True, limit=None):
    after = [y for y in domain if not safe or gain(y) >= gain(start)]
    def order(node):
        y, path = node
        return (-gain(y), len(path), sum(path), path)
    destination, path = min(paths(start, after, edge, limit), key=order)
    if gain(destination) > gain(start):
        return path
    # Offer a genuinely useful but unaffordable replacement to the
    # ledger and continue with the intact original on its refusal.
    desired = max(domain, key=gain, default=start)
    return (desired,) if gain(desired) > gain(start) else ()


@lru_cache(maxsize=None)
def schedule(mode, m, a, n, net):
    credit = mode not in ("prior", "single", "double")
    if mode == "prior":
        c = prior.choose("contract", m, a, net)
        return (c,) if c != a else ()
    if not m:
        return ()
    bound = m+n*n
    high = min(net//72, bound)
    if mode != "uncapped":
        high = min(high, 2*a)
    def gain(c):
        return min(bound, prior.reach(net,c))
    def legal(x,y):
        return peak(m,x,y,credit) <= TOTAL
    return solve(a, range(m, high+1), gain, legal, not mode.startswith("unguarded"),
                 1 if mode.startswith("single") else None)


def fail(mode, number):
    return ((number == 1 and mode.endswith("_first"))
            or (number == 2 and (mode.endswith("_second") or mode == "unguarded_fail")))


def forecast_one(profile, count, early, late, mode):
    first = 300 if profile == "price" else 513
    narrow = 4*sum(max(1, ((i << 3).bit_length()+7)//8) for i in range(first))
    wide, probe = files(profile, count)
    table1 = ring(first)+narrow
    table2 = ring(count)+min(wide, count*24)
    flat = TOTAL-ring(first)-first*24
    spill = narrow*2+wide+probe
    high = admitted = 40+2*(CAP//8+48)+32
    slots = selected = fallback = retained = 0
    requested = committed = denied = failed = first_request = refusal = 0

    def result(status, refused=0, unwound=0):
        limited = status == "limit"
        return (status, 0 if limited else early+late, high, spill, spill if limited else 0,
                int(limited)+int(denied > 0), refusal+refused, unwound, selected, fallback,
                retained, requested, committed, denied, failed, admitted, first_request)

    for i, target in enumerate((early, early+late)):
        if i:
            credit = mode not in ("prior", "single", "double")
            path = schedule(mode, early, slots, count, TOTAL-table2)
            for step, c in enumerate(path, 1):
                header = 48*c
                requested += header
                if not first_request:
                    first_request = header
                need = peak(early, slots, c, credit)
                if need > TOTAL:
                    refusal = need-72*slots
                    denied = header
                    break
                admitted += need-72*slots
                high = max(high, 40+need)
                if fail(mode, step):
                    failed = header
                    break
                committed += header
                slots = c
        live = 40+slots*72
        table = table1 if not i else table2
        packed = not i or wide <= 24*count
        selected += int(packed)
        fallback += int(not packed)
        if live+table > CAP:
            return result("limit", table, live)
        admitted += table
        high = max(high, live+table)
        read = reader(CAP-live-table)
        if live+table+read > CAP:
            return result("limit", read, live+table)
        admitted += read
        if packed:
            retained += wide if i else narrow
        fixed = 40+table+read
        high = max(high, fixed+slots*72)
        while slots < target:
            extra = () if i else (flat-reader(flat), TOTAL-table2)
            j = next_step(slots, CAP-fixed, *extra)
            required = staged_peak(slots, j)
            if required > CAP-fixed:
                return result("limit", required-slots*72, fixed+slots*72)
            admitted += required-slots*72
            high = max(high, fixed+required)
            slots = j
    return result("ok")


def forecast():
    for profile, n, early, late, modes in scenarios():
        for mode in modes:
            yield profile, n, early, late, mode, *forecast_one(profile, n, early, late, mode)


if __name__ == "__main__":
    print(*HEADER, sep="\t")
    for row in forecast():
        print(*row, sep="\t")
