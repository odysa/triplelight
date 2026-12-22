"""An independent row-merge model that keeps the positive cut inside its pending iterator."""

from collections import Counter
from heapq import heappop, heappush
import json
import sys

from . import role_implicit as prior
from .role_costs import require


PAST = "b763badef193554761f9d135ce83c2f81abd7ed1941be5edb68a968976e5532c"
PACKET = prior.PACKET.with_name("borrowed.json")


def encode(pending, upcoming, last):
    """Commit only after a raw merge pop, or initialize all words to zero."""
    require(upcoming is None or upcoming > last, "cached head must follow the last raw ID")
    if isinstance(pending, tuple):
        a, b, head = pending
        require(0 <= a < b < 1 << 64, "nonempty alias suffix")
    else:
        require(pending is None or (pending == last and upcoming is None), "head not consumed")
        a = b = int(pending is not None)
        head = 0 if pending is None else pending
    return a, b, head, last, last if upcoming is None else upcoming


def decode(fields):
    a, b, head, last, future = fields
    require(future >= last and a <= b, "invalid merge cut")
    upcoming = None if future == last else future
    if a == b:
        require(a in (0, 1), "unknown tag")
        return (head if a == 1 else None), upcoming, last
    return (a, b, head), upcoming, last


def merge(groups, retain, visible=None):
    """One physical list. The stored ID belongs to the last completed positive observation."""
    heads = iter(sorted(groups))
    heap = []
    state = encode(None, None, 0)
    charges = Counter()
    for head, aliases in groups.items():
        require([head, *aliases] == sorted(set([head, *aliases])), "unordered aliases")
    while True:
        pending, future, last = decode(state)
        if pending is not None:
            if isinstance(pending, tuple):
                lo, end, owner = pending
            else:
                owner = pending
                lo, end = 0, len(groups[owner])
            # Only look at one member of one span when resuming.
            if visible is not None:
                while lo < end and groups[owner][lo] not in visible:
                    lo += 1
            if lo < end:
                heappush(heap, (groups[owner][lo], owner, lo, end))
                charges["pushes"] += 1
        if future is None:
            future = next(heads, None)
        if heap and (future is None or heap[0][0] < future):
            x, owner, i, end = heappop(heap)
            pending = (i+1, end, owner) if i+1 < end else None
            charges["alias"] += 1
            charges["terminal"] += int(pending is None)
        elif future is not None:
            x = owner = pending = future
            future = None
            charges["head"] += 1
        else:
            return
        state = encode(pending, future, x)
        require(decode(state) == (pending, future, x), "head or literal lost")
        if x == owner or x in retain:
            yield owner, state[3], charges.copy()
        else:
            charges["suppressed"] += 1


def header(width, compact_wide=False):
    if width > 128:
        return 8 if compact_wide else 16
    return prior.header(width)-8


def forecast():
    """Keep the table and selection prices separate from possible physical row savings."""
    require(prior.digest(prior.PACKET.read_bytes()) == PAST, "different baseline")
    cuts, history, orders = prior.load_frozen()
    baseline = json.loads(prior.PACKET.read_bytes())
    packet = dict(fields=list(prior.FIELDS), implicit=PAST, cuts=prior.CUTS)
    result = {}
    for family in ("panels", "extras"):
        tables = packet[family] = {}
        jobs = prior.small.trials(cuts[family], history[family], orders[family])
        for label, key, width, row, values in jobs:
            old, finger, small = prior.controls(width, row, values)
            now = prior.estimate(width, row, values, header(width))
            tables.setdefault(label, []).append(" ".join(map(str, (*key, *now))))
            full = prior.estimate(width, row, values, header(width, True))
            work = Counter(n=1, live=row["live"], no_start=int(not values), wide=int(width > 128))
            if width > 128 or not values:
                require(old[2:] == now[2:], "unchanged baseline price")
            for arm, control in (("implicit", old), ("finger", finger), ("small", small), ("wide", full)):
                for k in (3, 4, 5):
                    a, b = (control, now) if arm != "wide" else (now, control)
                    delta = a[k]-b[k]
                    require(delta >= 0, "larger envelope")
                    field = arm+"_"+prior.FIELDS[k]
                    work[field+"_saved"] = delta
                    work[field+"_lower"] = int(delta > 0)
            result.setdefault(family, Counter()).update(work)
        for label, lines in tables.items():
            require(prior.decode(lines).keys() == prior.decode(baseline[family][label]).keys(),
                    "different applications")
        require(set(tables) == set(baseline[family]), "different labels")
        require(result[family]["n"] == (1248 if family == "panels" else 960), "coverage")
    return packet, result


def verify():
    expected, report = forecast()
    require(json.loads(PACKET.read_bytes()) == expected, "different front forecast")
    return report


if __name__ == "__main__":
    data = forecast()[0] if sys.argv[1:] == ["--generate"] else verify()
    print(json.dumps(data, sort_keys=True, indent=2))
