"""Geometric re-packing of the live first-label exceptions. Untimed reference."""
from bisect import bisect_left
from collections import Counter

from .residual import Missing
from .slots import Remap


class Shrinking:
    """Immutable physical order, compact active arrays and an isolated fold per phase."""

    stopped_at = None

    def __init__(self, when="immediate", *, direct=True):
        if when not in ("once", "boundary", "immediate", "pressure"):
            raise ValueError("invalid restart condition")
        self._when = when
        self._direct = direct
        self.phases = []
        self._past = Counter()
        self._missed = Counter()
        self._initial_cap = {}
        self._support = Counter()
        self.triggers = 0
        self._load = []
        self._charged = 0
        self.mark_replays = 0

    def install(self, rows, labels, columns, width):
        n = len(columns)
        self.n, self.width = n, width
        self.future = Missing(n, labels, rows=rows if self._direct else None, columns=columns)
        self._owners = [0] * n
        self._order = list(range(n))
        self._local = dict(enumerate(self._order))
        self._map = Remap(n, "deficit", width=width)
        for j in self._order:
            if not self.future.active(j):
                self._map.change(j, None)
        self._basis = None
        return self

    def passive(self, j):
        return not self.future.active(j)

    def _archive(self):
        self._map.validate()
        counters = self._map.counters()
        self._past["high"] = max(self._past["high"], counters["high"])
        for name in ("queries", "nodes", "probes", "local", "reuses", "fills", "bits",
                     "cleared", "compactions"):
            self._past[name] += counters[name]
        if self.phases:
            self.phases[-1]["builds"] = self._map.slots()["slot_builds"]

    def _rebuild(self):
        self._archive()
        old = len(self._order)
        self._order = [j for j in self._order if self.future.active(j)]
        self._basis = len(self._order)
        self._local = {j: i for i, j in enumerate(self._order)}
        if self._basis != self.future.live or self.phases and 2 * self._basis > old:
            raise ArithmeticError("bad compacted size")
        self._map = Remap(self._basis, "deficit", width=self.width)
        for i, j in enumerate(self._order):
            if self._owners[j]:
                self._map.change(i, self._owners[j])
            for v in self.future.known[j]:
                self._map.mark(i, v)
                self.mark_replays += 1
        self._map.flush(self.width + 1)
        self.phases.append({"row": self.future.row, "size": self._basis})

    def start(self, label):
        for j in self.future.step(label):
            self._drop(j)
        self._load.append(self.future.live)
        self._trigger(boundary=True)

    def _trigger(self, *, boundary=False):
        if self._when in ("once", "pressure") or self._when == "boundary" and not boundary:
            return
        if self._basis and 2 * self.future.live <= self._basis:
            self._rebuild()

    def code(self, rank):
        return self._map.code(rank)

    def _drop(self, j):
        if self._owners[j]:
            self._support[self._owners[j]] -= 1
        self._map.change(self._local[j], None)

    def change(self, j, rank):
        if self._owners[j] is None or rank and self._owners[j]:
            raise ArithmeticError("invalid owner transition")
        if self.future.active(j):
            if rank is None:
                self._drop(j)
                self.future.remove(j)
                self._trigger()
            else:
                self._map.change(self._local[j], rank)
                self._support[rank] += 1
        self._owners[j] = rank

    def mark(self, j, label):
        if self.future.active(j):
            self._map.mark(self._local[j], label)
        if self.future.hit(j, label):
            self._drop(j)
            self._trigger()

    def flush(self, rank):
        if self._basis is None and rank == self.width + 1:
            self._rebuild()
        else:
            self._map.flush(rank)

    def successor(self, start, label, reached):
        i = self._map.successor(bisect_left(self._order, start), label, reached)
        return self.n if i == len(self._order) else self._order[i]

    def missed(self, row, rank):
        """Check the lifetime-support bound at each real fallback jump."""
        if self._basis is None:
            raise ArithmeticError("overflow without a restart")
        key = self.future.row, rank
        cap = self._basis // (self.width + 1)
        if self._when == "pressure":
            cap = min(cap, 2 * self.future.live // (self.width + 1))
            if self._support[rank] > cap:
                self.triggers += 1
                self._rebuild()
                if not self._map.code(rank):
                    raise ArithmeticError("heavy owner left unpacked after trigger")
                return
        if not self._missed[key]:
            self._charged += cap
            self._initial_cap[key] = cap
        self._missed[key] += 1
        if self._missed[key] > self._initial_cap[key]:
            raise ArithmeticError("too many fallback positions")

    def slots(self):
        return self._map.slots()

    def counters(self):
        values = self._map.counters()
        for key, value in self._past.items():
            values[key] = max(value, values[key]) if key == "high" else value + values[key]
        return values

    def validate(self):
        self._map.validate()
        active = Counter(r for j, r in enumerate(self._owners) if r and self.future.active(j))
        if active != self._support:
            raise ArithmeticError("incorrect active owner counts")
        if self.phases:
            self.phases[-1]["builds"] = self._map.slots()["slot_builds"]
        if sum(p["size"] for p in self.phases) > 2 * self.n:
            raise ArithmeticError("compaction work exceeds geometric series")
        local_bound = sum(2 * self._load[row] // (self.width + 1) for row, _ in self._missed)
        if self._when != "once" and self._charged > local_bound:
            raise ArithmeticError("witness charge exceeds shrinking bound")
        self.future.validate()

    def evidence(self):
        return dict(phases=self.phases, probes=self.future.probes, moves=self.future.moves,
                    reverse_facts=sum(map(len, self.future.known)), replays=self.mark_replays,
                    owner_facts=len(self._missed), jumps=sum(self._missed.values()) + self.triggers,
                    triggers=self.triggers, bound=self._charged + self.triggers,
                    build_positions=sum(p["size"] * p["builds"] for p in self.phases))
