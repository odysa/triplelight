"""Exact charged schedules on ordered forest supports by marked typical sequences."""
from collections import Counter
from itertools import product


def _typical(a, lo, hi):
    """Keep endpoints of the irreducible steps in a closed index interval."""
    keep = [lo]
    for i in range(lo+1, hi+1):
        if a[keep[-1]] == a[i]:
            continue
        keep.append(i)
        while len(keep) > 2:
            low = high = a[i]
            for j in range(len(keep)-2, -1, -1):
                x = a[keep[j]]
                low, high = min(x, low), max(x, high)
                if j < len(keep)-2 and abs(x-a[i]) == high-low:
                    del keep[j+1:-1]
                    break
            else:
                break
    if len(keep) > 1:
        keep[-1] = hi
    return keep


def _pack(levels, pivot, chunks):
    left = _typical(levels, 0, pivot)
    keep = left+_typical(levels, pivot+1, len(chunks))
    keep[-1] = len(chunks)
    key = tuple(levels[i] for i in keep), len(left)-1
    ropes = tuple(chunks[i] if j == i+1 else chunks[i:j] for i, j in zip(keep, keep[1:]))
    return key, ropes


def _lower(a, b):
    """A repetition alignment of a and b with a no larger at every cut."""
    if a[0] > b[0] or a[-1] > b[-1]:
        return False
    prev = [True]+[False]*(len(b)-1)
    for x in a:
        row = [False]*len(b)
        for j, y in enumerate(b):
            if x <= y and (prev[j] or (j and (prev[j-1] or row[j-1]))):
                row[j] = True
        prev = row
    return prev[-1]


def _dominates(a, b):
    x, i = a
    y, j = b
    return _lower(x[:i+1], y[:j+1]) and _lower(x[i+1:], y[j+1:])


def _minimal(table):
    kept = {}
    for key, rope in table.items():
        if any(_dominates(u, key) for u in kept):
            continue
        for u in list(kept):
            if _dominates(key, u):
                del kept[u]
        kept[key] = rope
    return kept


def _merge(x, cost, parts, lo, hi, output, stats):
    """Interleave each child word and one marked step, respecting the connecting arcs."""
    start = (0,)*len(parts)
    count = sum(len(rope) for _, _, rope in parts)+1
    stack = [(start, None, (0,), ())]
    while stack:
        cursor, pivot, levels, chunks = stack.pop()
        stats["cuts"] += 1
        if len(chunks) == count:
            key, ropes = _pack(levels, pivot, chunks)
            output.setdefault(key, ropes)
            continue
        ready = pivot is None
        for k, (before, (values, mark), rope) in enumerate(parts):
            i = cursor[k]
            if before and i <= mark:
                ready = False
            if i == len(rope) or (not before and i == mark and pivot is None):
                continue
            up = levels[-1]+values[i+1]-values[i]
            if lo <= up <= hi:
                new = cursor[:k]+(i+1,)+cursor[k+1:]
                stack.append((new, pivot, levels+(up,), chunks+(rope[i],)))
        if ready and lo <= levels[-1]+cost <= hi:
            stack.append((cursor, len(chunks), levels+(levels[-1]+cost,), chunks+(x,)))


def _unpack(rope, labels):
    todo = [rope]
    while todo:
        item = todo.pop()
        if isinstance(item, tuple):
            todo.extend(reversed(item))
        elif labels[item] is not None:
            yield labels[item]


class _Tree:
    """An oriented event tree. Each edge stores a bound on the crossing refund."""

    def _new(self, price=0, cell=None):
        self.price.append(price)
        self.label.append(cell)
        self.adj.append([])
        return len(self.price)-1

    def _edge(self, x, y, fee=0):
        self.adj[x].append((y, False, fee))
        self.adj[y].append((x, True, fee))

    def __init__(self, profile):
        self.price, self.label, self.adj = [], [], []
        tail = self._new()
        last = {}
        for i, j in profile.support.positions():
            pair = i, j
            opening = self._new(sum(profile.steps[pair]), pair)
            closing = self._new(-profile.ends[pair])
            total = 0
            for axis, k in enumerate(pair):
                fee = profile.fees[axis][k]-profile.rest[axis][k]
                total += fee
                owner = axis, k
                if owner in last:
                    self._edge(last[owner], opening, fee)
                last[owner] = closing
            self._edge(opening, closing, total)
        seen = set()
        for start in range(1, len(self.price)):
            if start in seen:
                continue
            walk = [start]
            seen.add(start)
            degree = 0
            for x in walk:
                degree += len(self.adj[x])
                for y, _, _ in self.adj[x]:
                    if y not in seen:
                        walk.append(y)
                        seen.add(y)
            if degree != 2*(len(walk)-1):
                raise ValueError("expected a forest support")
            child = next(v for v in walk if len(self.adj[v]) == 1)
            join = self._new()
            self._edge(tail, join)
            self._edge(join, child)
            tail = join
        self.nodes = [(0, 0, 0)]
        seen = {0}
        for x, _, _ in self.nodes:
            children = [entry for entry in self.adj[x] if entry[0] not in seen]
            self.adj[x] = children
            for y, before, fee in children:
                seen.add(y)
                self.nodes.append((y, 0, fee) if before else (y, -fee, 0))

    def trial(self, limit, stats):
        tables = {}
        for x, low, extra in reversed(self.nodes):
            child = []
            for y, before, _ in self.adj[x]:
                child.append([(before, key, rope) for key, rope in tables.pop(y).items()])
            result = {}
            for parts in product(*child):
                _merge(x, self.price[x], parts, low, limit+extra, result, stats)
            if not result:
                return None
            stats["distinct"] += len(result)
            result = _minimal(result)
            tables[x] = result
            stats["words"] += len(result)
            stats["max_table"] = max(stats["max_table"], len(result))
        return list(_unpack(next(iter(tables[0].values())), self.label))


def solve(profile, *, stats=None):
    """Return the exact trial peak and a minimizing legal cell schedule."""
    if stats is None:
        stats = Counter()
    tree = _Tree(profile)
    base = sum(map(sum, profile.rest))
    total = sum(map(sum, profile.fees))
    unit = max((x for side in profile.fees for x in side), default=0)
    n = len(profile.steps)
    height = (max(1, n)-1).bit_length()
    high = min(total, base+(max(1, height)+1)*unit)
    low = max(base, unit)
    answer = None
    jump = 1
    while low <= high:
        limit = min(high, low+jump-1) if answer is None else (low+high)//2
        stats["trials"] += 1
        order = tree.trial(limit, stats)
        if order is None:
            low = limit+1
            jump *= 2
        else:
            answer = limit, order
            high = limit-1
    if answer is None:
        raise ArithmeticError("no witness at centroid ceiling")
    return answer
