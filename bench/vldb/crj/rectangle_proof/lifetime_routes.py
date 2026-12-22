"""A sparse reachability DAG for selected cells of an ordered product with holes."""


def _representatives(keys):
    """Keep each marked coordinate and one intervening ordinary rank per gap."""
    ranks = []
    for x in sorted(keys):
        if ranks and ranks[-1]+1 < x:
            ranks.append(x-1)
        ranks.append(x)
    return ranks


class _Unions:
    """Append-only DAG nodes. Each node points to earlier constituent sets."""
    def __init__(self, width):
        self.links = []
        self._base = 1 << (width-1).bit_length()
        self._labels = [-1]*(2*self._base)
        self.probes = self.writes = 0

    def _join(self, inputs, real=False):
        prev = tuple(dict.fromkeys(v for v in inputs if v >= 0))
        if not real and len(prev) <= 1:
            return prev[0] if prev else -1
        self.links.append(prev)
        return len(self.links)-1

    def _put(self, k, tag):
        self._labels[k] = self._join((self._labels[k], tag))
        self.writes += 1

    def add(self, start, stop, tag):
        """Union the same immutable route into a contiguous range of columns."""
        if tag < 0:
            return
        lo, hi = self._base+start, self._base+stop
        while lo < hi:
            if lo & 1:
                self._put(lo, tag)
                lo += 1
            if hi & 1:
                hi -= 1
                self._put(hi, tag)
            lo //= 2
            hi //= 2

    def first(self, position, right, *, real=False):
        """A real cell receives a separate vertex even when no route lies below."""
        labels = [right]
        k = self._base+position
        while k:
            self.probes += 1
            labels.append(self._labels[k])
            k //= 2
        return self._join(labels, real)

    def freeze(self, events):
        """Discard transient results and number retained nodes topologically."""
        live = set(events.values())
        names = {}
        for v in range(len(self.links)-1, -1, -1):
            if v in live:
                names[v] = len(names)
                live.update(self.links[v])
        incoming = [[] for _ in names]
        for old, new in names.items():
            for after in self.links[old]:
                incoming[names[after]].append(new)
        ids = {p: names[v] for p, v in events.items()}
        return tuple(map(tuple, incoming)), ids


def routes(m, n, holes, marked, *, stats=None):
    """Return the precedence DAG and event IDs for selected real requests."""
    if m < 1 or n < 1:
        raise ValueError("positive dimensions required")
    omitted, cells = set(holes), set(marked)
    support = omitted | cells
    if omitted & cells or any(not (0 <= i < m and 0 <= j < n) for i, j in support):
        raise ValueError("invalid omission or absent marked event")
    if not cells:
        return (), {}
    rows = _representatives({i for i, _ in support})
    cols = _representatives({j for _, j in support})
    ranks = {v: j for j, v in enumerate(cols)}
    hidden, selected = {}, {}
    for i, j in omitted:
        hidden.setdefault(i, set()).add(ranks[j])
    for i, j in cells:
        selected.setdefault(i, set()).add(ranks[j])

    tree = _Unions(len(cols))
    previous, events = set(), {}
    spans = singles = 0
    for i in reversed(rows):
        missing = hidden.get(i, set())
        present = selected.get(i, set())
        right, stop = -1, len(cols)
        exceptions = sorted(missing | present | previous, reverse=True)
        for j in exceptions+[-1]:
            if j+1 < stop:
                # Inside this run the column sets below are already nested.
                left = tree.first(j+1, right)
                tree.add(j+1, stop, right)
                right = left
                spans += 1
            if j >= 0 and j not in missing:
                right = tree.first(j, right, real=j in present)
                tree.add(j, j+1, right)
                if j in present:
                    events[i, cols[j]] = right
                singles += 1
            stop = j
        previous = missing
    incoming, ids = tree.freeze(events)
    if stats is not None:
        stats.update(rows=len(rows), cols=len(cols), marked=len(cells), omitted=len(omitted),
                     spans=spans, singles=singles, probes=tree.probes, writes=tree.writes,
                     built=len(tree.links), links=sum(map(len, tree.links)),
                     vertices=len(incoming), arcs=sum(map(len, incoming)))
    return incoming, ids
