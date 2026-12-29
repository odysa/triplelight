"""Lower prices via a single network per active Lagrangian, with primal and dual checks."""

from collections import Counter, deque

from inventory import CAPACITY


class Network:
    def __init__(self, n):
        self.adj = [[] for _ in range(n)]
        self.to = []
        self.capacity = []
        self.left = []

    def arc(self, u, v, c):
        if c == 0:
            return
        assert c > 0 and u != v
        i = len(self.to)
        self.to.extend([v, u])
        self.capacity.extend([c, 0])
        self.left.extend([c, 0])
        self.adj[u].append(i)
        self.adj[v].append(i + 1)

    def maximize(self):
        source, sink = 0, 1
        while True:
            level = [-1] * len(self.adj)
            level[source] = 0
            queue = deque([source])
            while queue:
                u = queue.popleft()
                for i in self.adj[u]:
                    v = self.to[i]
                    if self.left[i] and level[v] == -1:
                        level[v] = level[u] + 1
                        queue.append(v)
            if level[sink] == -1:
                break
            at = [0] * len(self.adj)

            ceiling = sum(self.left[e] for e in self.adj[source])
            while self._send(source, sink, ceiling, level, at):
                pass
        selected = {t for t, x in enumerate(level) if x >= 0}
        return self.verify(selected), selected

    def _send(self, u, sink, budget, level, at):
        if u == sink:
            return budget
        while at[u] < len(self.adj[u]):
            e = self.adj[u][at[u]]
            v = self.to[e]
            if self.left[e] and level[v] == level[u] + 1:
                f = self._send(v, sink, min(budget, self.left[e]), level, at)
                if f:
                    self.left[e] -= f
                    self.left[e ^ 1] += f
                    return f
            at[u] += 1
        return 0

    def verify(self, selected):
        assert 0 in selected and 1 not in selected
        net = [0] * len(self.adj)
        cut = 0
        for i in range(0, len(self.to), 2):
            u, v = self.to[i + 1], self.to[i]
            c = self.capacity[i]
            f = self.left[i + 1]
            assert 0 <= f <= c and f + self.left[i] == c
            net[u] += f
            net[v] -= f
            if u in selected and v not in selected:
                cut += c
        assert cut == net[0] == -net[1] and not any(net[2:])
        return cut


class Objective:
    def __init__(self, case, z, directions=()):
        self.case = case
        self.rates = Counter(z)
        self.rows = []
        for item in directions:
            step = item["step"]
            assert type(step) is int and step > 0
            for t, a in item["prices"]:
                assert type(t) is int and 0 <= t < case.gaps and type(a) is int
                self.rates[t] += a * step
            for coeff, slots, tags in item["rows"]:
                assert len(slots) == len(set(slots)) and len(tags) == len(set(tags))
                assert type(coeff) is int and coeff > 0
                assert slots and all(
                    type(t) is int and 0 <= t < case.gaps for t in slots
                )
                assert all(type(t) is int for t in tags)
                self.rows.append((step * coeff, slots, set(tags)))
        assert all(
            type(t) is int and 0 <= t < case.gaps and type(v) is int and v >= 0
            for t, v in self.rates.items()
        )
        self.constant = -CAPACITY * sum(self.rates.values())
        self.linear = Counter()
        self.quad = Counter()
        self.cells = []
        for i in case.edge:
            self.linear[i] += (
                8 + 8 * int(i in case.fees) + sum(self.rates[t] for t in case.span(i))
            )
            if i in case.prev:
                self.quad[case.prev[i], i] -= 8
        for members in case.events.values():
            hits = [case.prev[j] for j in members if j in case.prev]
            if hits:
                self.cells.append(hits)
        if case.height == 1:
            assert not self.rows
            for t, batch in enumerate(case.batch):
                y = -(t + 1)
                cost = 8 * (case.width + 1)
                self.constant += cost
                self.linear[y] = 16 * len(batch) - cost
                for j in batch:
                    if j in case.prev:
                        self.quad[y, case.prev[j]] -= 16
        else:
            assert not case.full
            for members in case.events.values():
                self.constant += 24 if len(members) == 2 else 16
                for j in members:
                    if j in case.prev:
                        self.linear[case.prev[j]] -= 8 if len(members) == 2 else 16
                if len(members) == 2 and all(j in case.prev for j in members):
                    self.quad[tuple(sorted(case.prev[j] for j in members))] -= 8
        for weight, slots, tags in self.rows:
            assert tags <= {min(g) for g in self.cells}
            self.constant -= weight * ((CAPACITY * len(slots) + len(tags)) // 2)
            for group in self.cells:
                marked = int(min(group) in tags)
                loads = [sum(t in case.span(i) for t in slots) for i in group]
                coeff = [(a + marked) // 2 for a in loads]
                for i, a in zip(group, coeff, strict=True):
                    self.linear[i] += weight * a
                if len(group) == 2:
                    self.quad[tuple(sorted(group))] += weight * (
                        (sum(loads) + marked) // 2 - sum(coeff)
                    )
        assert all(c <= 0 for c in self.quad.values())

    def solve(self):
        net = Network(len(self.linear) + 2)
        ids = {v: i for i, v in enumerate(self.linear, 2)}
        offset = self.constant
        linear = self.linear.copy()
        for (i, j), q in self.quad.items():
            net.arc(ids[i], ids[j], -q)
            linear[i] += q
        for i, a in linear.items():
            if a < 0:
                net.arc(0, ids[i], -a)
                offset += a
            else:
                net.arc(ids[i], 1, a)
        flow, side = net.maximize()
        schedule = {i for i, node in ids.items() if i >= 0 and node in side}
        assert offset + flow == self.score(schedule)
        return offset + flow, schedule

    def score(self, schedule):
        bill, load = self.case.price(schedule)
        total = 8 * bill + sum(a * (load[t] - CAPACITY) for t, a in self.rates.items())
        for weight, slots, tags in self.rows:
            value = 0
            for g in self.cells:
                occupancy = sum(
                    t in self.case.span(i) for i in g if i in schedule for t in slots
                )
                value += (int(min(g) in tags) + occupancy) // 2
            total += weight * (value - (CAPACITY * len(slots) + len(tags)) // 2)
        return total


def special(gap):
    assert gap in [56, 216]
    return {
        "step": 4,
        "prices": [[gap, -1], [gap + 1, -1]],
        "rows": [[2, [gap, gap + 1], [504 + (1374 if gap > 56 else 0)]]],
    }
