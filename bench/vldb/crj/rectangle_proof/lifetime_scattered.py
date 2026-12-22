"""Price arbitrary omitted products using only named ownership and trigger events."""
from .lifetime_layers import Layers, project
from .lifetime_pair import pair
from .lifetime_routes import routes


def _last(shape, holes, axis, index):
    if not 0 <= index < shape[axis]:
        raise ValueError("unknown axis index")
    for k in range(shape[1-axis]-1, -1, -1):
        point = (k, index) if axis else (index, k)
        if point not in holes:
            return point
    raise ValueError("the named owner has no event")


def _ranks(incoming, parts):
    """Earliest covered main ranks and reachable singletons at every node."""
    a, b = map(len, parts[:2])
    tags = [[a, b, 0] for _ in incoming]
    for s, chain in enumerate(parts):
        for k, v in enumerate(chain):
            tags[v][min(s, 2)] = k if s < 2 else 1 << (s-2)
    for v in reversed(range(len(tags))):
        x, y, mask = tags[v]
        for u in incoming[v]:
            tag = tags[u]
            tag[0] = min(tag[0], x)
            tag[1] = min(tag[1], y)
            tag[2] |= mask
    return tags


class Scattered:
    """Expose the release chains and number of exceptions before any subset sweep."""
    def __init__(self, m, n, omitted, objects, *, stats=None):
        self._shape, self._holes = (m, n), set(omitted)
        self._fees = tuple(objects)
        self._owners = {}
        cells = set()
        for item in self._fees:
            cells.update(item.triggers)
            for s, owners in enumerate((item.rows, item.cols)):
                for index in owners:
                    if (s, index) not in self._owners:
                        end = _last(self._shape, self._holes, s, index)
                        self._owners[s, index] = end
        cells.update(self._owners.values())
        self._incoming, self._ids = routes(m, n, self._holes, cells, stats=stats)
        marked = {self._ids[p] for p in self._owners.values()}
        self._paths = pair(self._incoming, marked, stats=stats)
        names = {v: p for p, v in self._ids.items()}
        self.parts = tuple(tuple(names[v] for v in path) for path in self._paths)

    def prices(self):
        positions = {v: (s, k) for s, path in enumerate(self.parts)
                     for k, v in enumerate(path)}
        tags = _ranks(self._incoming, self._paths)

        def owner(axis, index):
            return positions[self._owners[axis, index]]

        def ranks(point):
            return tags[self._ids[point]]

        prices = (project(item, self.parts, owner, ranks) for item in self._fees)
        below = tuple(tags[v][2] for v, in self._paths[2:])
        return Layers(len(self.parts[0]), len(self.parts[1]), len(below), prices,
                      descendants=below)

    def _before(self, i, j):
        """Immediate real predecessors in the physical column and row."""
        x, y = i-1, j-1
        while x >= 0 and (x, j) in self._holes:
            x -= 1
        if x >= 0:
            yield x, j
        while y >= 0 and (i, y) in self._holes:
            y -= 1
        if y >= 0:
            yield i, y

    def expand(self, word):
        """Emit actual cells in an optimal or budgeted word's predecessor order."""
        m, n = self._shape
        latest = [-1]*m
        progress = [0]*len(self.parts)
        for side in word:
            u, v = self.parts[side][progress[side]]
            progress[side] += 1
            stack = [(u, v, False)]
            while stack:
                i, j, reached = stack.pop()
                if j <= latest[i]:
                    continue
                if reached:
                    latest[i] = j
                    yield i, j
                else:
                    stack.append((i, j, True))
                    stack.extend((a, b, False) for a, b in self._before(i, j))
        if any(count != len(self.parts[s]) for s, count in enumerate(progress)):
            raise ValueError("incomplete release word")
        for i in range(m):
            for j in range(latest[i]+1, n):
                if (i, j) not in self._holes:
                    yield i, j
