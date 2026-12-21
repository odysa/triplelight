"""Independent rank-interval and set-allocation model for pressure experiments."""
from dyadic_model import Aligned
from output_schedule import ENTRY
from pool_model import PAGES, SLOTS, Run, pages
from stream_certificate import require

POLICIES = ("size", "next", "area", "step", "two", "future")


def policy(trace, mode, now, end, first):
    """Price the prefix [first,end) by explicit arrival gaps."""
    times, widths = trace.arrival, trace.sizes
    volume = sum(widths[first:end])
    directory = (end-first)*ENTRY
    usage = pages(volume-directory)+pages(directory)
    second = False
    if mode == "size":
        score = usage
    elif mode == "next":
        score = times[end]
    else:
        stop = end
        if mode in ("two", "future") and end+1 < len(times) and times[end] < times[end+1]:
            n = volume+sum(widths[end:end+2])
            if pages(n-directory-2*ENTRY)+pages(directory+2*ENTRY) <= PAGES:
                stop += 1
                second = True
        unknown = times[stop]-times[end-1]-(stop-end+1)
        if mode == "future":
            unknown -= max(0, now-times[end-1]-1)
        require(unknown >= 0, "invalid prospective horizon")
        gap = sum(widths[end:stop+1])+58*unknown
        if mode != "area":
            gap += sum(widths[end-1:stop])
        score = volume*gap
    return (score, times[end], usage), second


def simulate(trace, mode, admit):
    """Track each run by its logical endpoints and reprice all waiting extents."""
    require(mode in POLICIES, "unknown pressure policy")
    store = Aligned("dyadic")
    times, widths = trace.arrival, trace.sizes
    pending = {}
    count = pressure = oversized = direct = bypass = active = peak = 0
    inspected = second = 0
    for t, i in enumerate(trace.order()):
        terminal = i+1 == len(times) or times[i+1] < t
        while True:
            if terminal and i not in pending:
                count += 1
                direct += 1
                break
            first, run = pending.get(i, (i, Run()))
            need = run.needed(widths[i])
            if need > PAGES:
                pending.pop(i)[1].write(store)
                count += 1
                oversized += 1
                continue
            if need-run.used() > len(store.free) or len(pending) == SLOTS and first == i:
                choices = [(end, start) for end, (start, _) in pending.items()]
                if admit and i not in pending:
                    choices.append((i+1, i))
                candidates = []
                for end, start in choices:
                    value, extended = policy(trace, mode, t, end, start)
                    candidates.append((value, end))
                    inspected += 1
                    second += int(extended)
                _, end = max(candidates)
                count += 1
                if end == i+1:
                    bypass += 1
                    direct += 1
                    break
                pending.pop(end)[1].write(store)
                pressure += 1
                continue
            pending.pop(i, None)
            run.extend(store, widths[i])
            peak = max(peak, PAGES-len(store.free))
            if terminal:
                run.write(store)
                count += 1
            else:
                pending[i+1] = first, run
                active = max(active, len(pending))
            break
    require(not pending and len(store.free) == PAGES and store.granted == store.pages,
            "unfinished schedule")
    return dict(chains=len(widths)-len(trace.edges()), runs=count, calls=store.requests+2*direct+2,
                direct=direct, bypass=bypass, pressure=pressure, oversized=oversized,
                inserted=store.inserted, grants=store.granted, active=active, peak=peak,
                views=store.segments, longest=store.longest, batches=store.requests,
                inspected=inspected, second=second)
