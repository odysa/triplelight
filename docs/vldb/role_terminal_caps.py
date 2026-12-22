"""Derive closed-owner refusals and successes from the two registered axes."""

from collections import Counter

from . import role_terminal_cases as cases
from .role_costs import require
from .role_implicit_width import slots


def request(n, m, b, guard, cap):
    left = [[i, 1] for i in range(1, n+1)]
    right = [[i, 1] for i in range(n+1, 2*n+1)]
    if b:
        right.append([2*n+m, 2])
    return dict(predicate=0, left=left, right=right, star=False, projection="Raw",
                policy="Meeting", positions=True, mask_words=4096, owner_keys=4096,
                retire=True, records=cap, guard=guard)


def sweep(n, m, b, cap, sealed):
    """All actual cap failures stop in the continuation reservation after a new literal."""
    setup = 4*(2*n+b)
    peak = setup
    for i in range(1, n+1):
        base = setup+(i-1)*(1 if sealed else 2*m+2)+6
        if base+6*m+b <= cap:
            peak = max(peak, base+6*m+b)
            continue
        # The first m-1 ordinary rounds each need six records. On the
        # last round the direct flag, if any, precedes the forward literal.
        ready = min(m-1, (cap-base)//6)
        due = int(b and ready+1 == m)
        rest = cap-base-6*ready-due
        require(ready >= 1 and rest in (1, 2, 4, 5), "not a registered refusal")
        forward = int(rest >= 4)
        peak = max(peak, base+6*ready+due+3*forward+1)
        return i, i-1, ready, forward, peak
    return n, n, 0, 0, peak


def tables(found, failed):
    return (16*(found+1)+8*(found+failed), 16*slots(found+1)+8*slots(found+failed))


def admission(n, m, b, cap, sealed):
    i, done, ready, took, peak = sweep(n, m, b, cap, sealed)
    refused = i != done
    attempted = [m*done+ready+int(refused), m*done+ready+took]
    positions = sum(attempted)
    ends = done*(m+1)
    folded = min(done, n-2)
    slots_skipped = folded*(n+b) - folded*(folded+1)//2
    paid = i*(i+1)//2 + sum(n+b-j for j in range(folded+1, done+1))
    tests = min(done, n+b-2)
    search = dict(starts=[i, i], events=[p+ends for p in attempted], ends=2*ends,
                  positions=positions, seeks=2*(ends+int(refused)), pairs=paid, reuse=paid-i,
                  rounds=attempted[0]+ends, peak_records=peak, meetings=0,
                  suppressed=0, alias_reads=0, diagonal="0")
    fold = dict(overflow_fallback=False, checks=tests, rows=folded,
                slots=slots_skipped, capacity=folded*b, hits=folded*b, credited=folded*b,
                tested=positions, rejected=positions-i*b)
    setup = sum(k.bit_length()-1 for size in (n, n+b) for k in range(1, size+1))
    lookup = dict(boundary=i*b, comparisons=attempted[0]+3*i if b else 4*i,
                  empty=attempted[1]-i if b else positions-2*i, exact=0,
                  exterior=attempted[0]-i if b else 2*i, gap=0, interior=i*b, issued=i*b,
                  owner_slots=2*n+b, probes=6*i*b, setup_comparisons=setup,
                  setup_moves=2*(2*n+b), slot_bytes=16)
    selection = dict(left=n, right=n+b, cells=paid, fallback=False, collisions=0,
                     occupied=40*(2*n+b), capacity=80*m, comparisons=0,
                     cursor_extra=32, extra_peak=max(88*m, 80*m+32*(i+1)))
    return i, done, ready, took, search, fold, lookup, selection


def price(n, m, b, cap, arm):
    require(m == 128 == n+b and arm in ("borrowed", "sealed"), "different controls")
    sealed = arm == "sealed"
    i, done, ready, took, search, fold, lookup, selection = admission(n, m, b, cap, sealed)
    complete = done == n
    high, reserve = tables(m, 0)
    occupied, slots_peak = 0, 0
    water = Counter()
    for j in range(1, i+1):
        cost, usable = 2*high, 2*reserve
        if j > done:
            cost, usable = map(sum, zip(tables(ready+took, 1-took),
                                        tables(ready, took), strict=True))
        if not sealed:
            cost += (j-1)*high
            usable += (j-1)*reserve
        headers = 32*(j+1)
        occupied = max(occupied, cost)
        slots_peak = max(slots_peak, usable)
        prior = slots(j-1) if slots(j-1) != slots(j) else 0
        pair = 56*(j+1)+672
        storage = 56*(slots(j)+3)+672
        for name, value in dict(
            aligned=selection["occupied"]+headers+cost,
            reserved=max(88*m, selection["capacity"]+headers+usable),
            boxed=pair, boxed_slots=storage, boxed_growth=storage+56*prior,
            with_tables=selection["occupied"]+pair+cost,
            with_slots=selection["capacity"]+storage+usable,
        ).items():
            water[name] = max(water[name], value)
    rates = dict(peak_bytes=occupied, peak_capacity_bytes=slots_peak,
                 meeting_probes=2*(m*done+ready), payment_probes=0, inserted=0, decreased=0)
    mask = dict(aliases=0, largest_axis=128, wide=False,
                aligned=[water.pop("aligned"), water.pop("reserved")])
    row = dict(guard=arm, projection="Raw", policy="Meeting",
               positions=True, retire=True, defer=False, selection=selection,
               rank_mask=mask, lookup=lookup, tables=rates, fold=fold, search=search)
    if complete:
        row["mass"] = str(2*n*b)
    else:
        row["failure"] = "query-Budget"
    if sealed:
        row["terminal"] = dict(ends=2*done, records_returned=2*done*(2*m+1),
                               bytes_returned=2*done*high, capacity_returned=2*done*reserve,
                               present=i+1, active=2, closed=done+1, pair_bytes=56, body_bytes=336,
                               **water)
    return row


def jobs():
    for name, n, m, flag in cases.CASES:
        forecasts = cases.prices(n, m, flag)
        for arm, tag in (("borrowed", "old"), ("sealed", "released")):
            maximum = forecasts[tag]
            for bound in (maximum, maximum-1, 2048):
                yield name, n, m, int(flag), arm, bound
