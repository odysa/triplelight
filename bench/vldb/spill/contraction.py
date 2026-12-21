"""Register transactional output replacement against a full discrete search."""
from functools import lru_cache

from .lengths import BOUNDARIES, CAP, DEMANDS, EXACT, HEADER as V9, MATCHED, files, reader, ring
from .staged import staged_peak

# The primary panel keeps the same first file (513 narrow rows, 3,976
# bytes) and a second build of 412 wide rows. Keep all previous controls.
PRIMARY = tuple((412, e, l) for e, l in DEMANDS)
EDGE = ((469, 513, 0), (412, 258, 287), (412, 258, 288))
# Three matching build records at a time. 'price' also has only 300
# records in the first pair. Early and late count answers, not probes.
FAN = ((185, 258, 435), (185, 258, 438), (185, 258, 441), (185, 258, 444),
       (185, 297, 402), (185, 298, 402), (185, 299, 399))
PRICE = ((64, 507, 120), (64, 507, 168), (64, 507, 171),
         (64, 510, 120), (64, 510, 123), (64, 510, 162))
MODES = ("fixed", "shrink", "contract")
FAULTS = ("deny_rows", "deny_tags")
HEADER = (*V9, "requested", "committed", "denied", "failed")
TOTAL = CAP-40


def cohorts():
    return (("wide", PRIMARY), ("wide", BOUNDARIES), ("shifted", MATCHED),
            ("exact", EXACT), ("edge", EDGE), ("fan", FAN), ("price", PRICE))


@lru_cache(maxsize=None)
def moves(n, room):
    return tuple(j for j in range(n+1, room//72+1) if staged_peak(n, j) <= room)


@lru_cache(maxsize=None)
def next_step(n, room, old_room=None, later=None):
    choices = moves(n, room)
    if not choices:
        return n+1
    old = min(n+max(n, 1), max(choices))
    if old_room is not None:
        protected = [j for j in choices if 72*j+48*n <= old_room]
        if protected and max(protected) < n+max(n, 1):
            return max(protected)
    if old == max(choices) or staged_peak(old, max(choices)) <= room:
        return old
    if later is None:
        return max(choices)
    fitting = [j for j in choices if later-72*j >= reader(later-72*j)]
    b = max([old, *fitting])
    return b if staged_peak(old, b+1) > max(room, later-4224) else old


@lru_cache(maxsize=None)
def reach(net, c):
    free = net-72*c
    if free < reader(free):
        return 0
    return max(moves(c, net-reader(free)), default=c)


def choose(mode, m, a, net):
    if mode == "fixed" or m >= a:
        return a
    if mode == "shrink":
        return m
    # Search every smaller capacity. Keep the paid result when it ties.
    # Among improvements prefer the smallest request. If all improving
    # requests exceed the budget, charge the best unconstrained one.
    gains = [c for c in range(m, a) if reach(net, c) > reach(net, a)]
    feasible = [c for c in gains if 72*a+48*c <= TOTAL]
    return max(feasible or gains, key=lambda c: reach(net, c), default=a)


def forecast_one(profile, count, early, late, mode):
    first = 300 if profile == "price" else 513
    # Enumerate the actual common lane width required by each position.
    narrow = 4*sum(max(1, ((i << 3).bit_length()+7)//8) for i in range(first))
    wide, probe = files(profile, count)
    table1 = ring(first)+narrow
    table2 = ring(count)+min(wide, count*24)
    flat = TOTAL-ring(first)-first*24
    spill = narrow*2+wide+probe
    peak = 40+2*(CAP//8+48)+32
    slots = selected = fallback = retained = 0
    requested = committed = denied = failed = 0

    def result(status, refused=0, unwound=0):
        limited = status == "limit"
        return (status, 0 if limited else early+late, peak, spill, spill if limited else 0,
                int(limited)+int(denied > 0), denied+refused, unwound, selected, fallback,
                retained, requested, committed, denied, failed)

    for i, target in enumerate((early, early+late)):
        if i:
            c = choose(mode, early, slots, TOTAL-table2)
            if c < slots:
                requested = 48*c
                if requested+72*slots > TOTAL:
                    denied = requested
                else:
                    peak = max(peak, 40+requested+72*slots)
                    if mode in FAULTS:
                        failed = requested
                    else:
                        committed = requested
                        slots = c
        live = 40+slots*72
        table = table1 if not i else table2
        packed = not i or wide <= 24*count
        selected += int(packed)
        fallback += int(not packed)
        if live+table > CAP:
            return result("limit", table, live)
        peak = max(peak, live+table)
        read = reader(CAP-live-table)
        if live+table+read > CAP:
            return result("limit", read, live+table)
        if packed:
            retained += wide if i else narrow
        fixed = 40+table+read
        peak = max(peak, fixed+slots*72)
        while slots < target:
            args = () if i else (flat-reader(flat), TOTAL-table2)
            j = next_step(slots, CAP-fixed, *args)
            required = staged_peak(slots, j)
            if required > CAP-fixed:
                return result("limit", required-slots*72, fixed+slots*72)
            peak = max(peak, fixed+required)
            slots = j
    return result("ok")


def forecast():
    for profile, cases in cohorts():
        for case in cases:
            arms = MODES if profile in ("wide", "shifted") else (*MODES, *FAULTS)
            for mode in arms:
                yield profile, *case, mode, *forecast_one(profile, *case, mode)


if __name__ == "__main__":
    print(*HEADER, sep="\t")
    for row in forecast():
        print(*row, sep="\t")
