"""Ordered charged search on arbitrary supports by inserting split events."""
from collections import Counter, defaultdict

from .lifetime_typical import _lower, _typical, _unpack


def _compress(levels, marks, steps):
    """Compress only the intervals between externally visible transitions."""
    keep = [0]
    exposed = []
    for x, i in (*marks, (None, len(steps))):
        start = keep[-1]
        keep.extend(_typical(levels, start, i)[1:])
        if keep[-1] < i:
            # A flat block may contain actual jobs. Preserve one step for expansion.
            keep.append(i)
        if x is not None:
            exposed.append((x, len(keep)-1))
            keep.append(i+1)
    key = tuple(levels[i] for i in keep), tuple(exposed)
    rope = tuple(steps[i] if i+1 == j else steps[i:j] for i, j in zip(keep, keep[1:]))
    return key, rope


def _gaps(key):
    levels, marks = key
    i = 0
    for _, j in marks:
        yield levels[i:j+1]
        i = j+1
    yield levels[i:]


def _below(a, b):
    return all(_lower(x, y) for x, y in zip(_gaps(a), _gaps(b)))


def _minimal(table):
    groups = defaultdict(dict)
    for key, rope in table.items():
        kept = groups[tuple(x for x, _ in key[1])]
        if any(_below(u, key) for u in kept):
            continue
        for u in list(kept):
            if _below(key, u):
                del kept[u]
        kept[key] = rope
    return {k: v for group in groups.values() for k, v in group.items()}


def _insert(v, added, rent, boundary, table, budget, stats):
    result = {}
    for (levels, marks), rope in table.items():
        slots = dict(marks)
        floor, ceiling = 0, len(rope)
        price = rent
        changes = [0]*len(levels)
        for u, amount in added:
            at = slots[u]
            if u < v:
                floor = max(floor, at+1)
                changes[at+1] += amount
                price -= amount
            else:
                ceiling = min(ceiling, at)
                changes[at+1] -= amount
                price += amount
        running = 0
        base = []
        for delta, level in zip(changes, levels):
            running += delta
            base.append(level+running)
        for i in range(floor, ceiling+1):
            stats["gaps"] += 1
            # Every cut after v includes its new signed price. The cut immediately
            # before v appears twice, once on each side of the insertion.
            shifted = base[:i+1]+[x+price for x in base[i:]]
            if max(shifted) > budget:
                continue
            keep = [(x, j+int(i <= j)) for x, j in marks if x in boundary]
            if v in boundary:
                keep.append((v, i))
                keep.sort(key=lambda pair: pair[1])
            key, path = _compress(shifted, keep, rope[:i]+(v,)+rope[i:])
            result.setdefault(key, path)
    stats["distinct"] += len(result)
    return _minimal(result)


class _Events:
    """Even IDs are purchases. Odd IDs are refunds. Arcs follow increasing IDs."""
    def __init__(self, profile):
        self.cells = list(profile.support.positions())
        self.links = [[] for _ in range(2*len(self.cells))]
        self.rent = [0]*len(self.links)
        axis = profile.support.rows, profile.support.cols
        seen = {}
        for rank, pair in enumerate(self.cells):
            x = 2*rank
            active = 0
            for i, endpoint in enumerate(pair):
                owner = i, endpoint
                previous = seen.get(owner)
                old = 0
                if previous is not None:
                    y, old = previous
                    self._connect(y, x, old)
                total = old+profile.steps[pair][i]
                active += total
                seen[owner] = x+1, total
                if pair[1-i] == axis[i][endpoint][-1]:
                    self.rent[x+1] += profile.rest[i][endpoint]
            self._connect(x, x+1, active)

    def _connect(self, a, b, amount):
        self.links[a].append((b, amount))
        self.links[b].append((a, amount))

    def _scan(self, layout, budget, stats):
        """Layout can be an arbitrary permutation of any initial segment of job IDs."""
        stats["scans"] += 1
        where = {x: i for i, x in enumerate(layout)}
        end = len(layout)
        last = {x: max((where[y] for y, _ in self.links[x] if y < end), default=-1)
                for x in layout}
        active = set()
        states = {((0,), ()): ()}
        for i, v in enumerate(layout):
            prior = [(u, fee) for u, fee in self.links[v] if u < end and where[u] < i]
            for u, _ in prior:
                if last[u] == i:
                    active.remove(u)
            if last[v] > i:
                active.add(v)
            states = _insert(v, prior, self.rent[v], active, states, budget, stats)
            stats["front"] = max(stats["front"], len(active))
            stats["largest"] = max(stats["largest"], len(states))
            stats["saved"] += len(states)
            if not states:
                return None
        return list(_unpack(next(iter(states.values())), range(end)))

    def price(self, schedule):
        """Peak for the induced graph on an initial segment in a legal order."""
        live = peak = 0
        for v in schedule:
            live += self.rent[v]
            for u, fee in self.links[v]:
                if u < len(schedule):
                    live += fee if v < u else -fee
            peak = max(peak, live)
        return peak

    def reinsert(self, budget, stats):
        incumbent = []
        for v in range(len(self.links)):
            incumbent.append(v)
            stats["priced"] += len(incumbent)
            if self.price(incumbent) > budget:
                incumbent = self._scan(incumbent, budget, stats)
                if incumbent is None:
                    return None
        return incumbent


def attempt(profile, budget, *, layout=None, stats=None):
    """Return a witness or None. An optional layout orders scan jobs, never service."""
    if stats is None:
        stats = Counter()
    if budget < 0:
        return None
    events = _Events(profile)
    if layout is None:
        jobs = events.reinsert(budget, stats)
    else:
        sequence = tuple(layout)
        if sorted(sequence) != list(range(len(events.links))):
            raise ValueError("need every event exactly once")
        jobs = events._scan(sequence, budget, stats)
    if jobs is None:
        return None
    return [events.cells[x//2] for x in jobs if x % 2 == 0]
