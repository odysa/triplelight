"""All positive labels as a temporary ordered disjointness index."""
from functools import partial
from random import Random

from .reserve import _factor
from .two_ends import _Run, _play
from .witness_index import Roster


class _Arrivals:
    def __init__(self, width, stats):
        self.stats, self.strip_side = stats, None
        self.labels, self.known = (), ()

    def add(self, side, i, v):
        self.stats["incidences"] += 1
        if self.strip_side is not None:
            if self.strip_side == side:
                self.index.expose(v)
            else:
                self.index.defer(i, v)

    def begin(self, side, index, tape, star):
        self.strip_side, self.index = side, index
        index.open(tape, star)

    def end(self):
        self.index.close()
        self.strip_side = None


class _All(_Run):
    def __init__(self, *args, mode, direct, picker, star=False, roster=Roster):
        slots = partial(roster, mode=mode, direct=direct, picker=picker)
        super().__init__(*args, slots=slots)
        for d, axis in enumerate(self.axes):
            axis.slots.attach(axis, self.axes[1-d])
        self.mode, self.direct, self.star = mode, direct, star

    def known(self, i, j, a, b):
        before = self.view.work["memberships"]
        if self.meet.strip_side is None:
            result = self.view._first(a, b)
            self.stats["corner_lookups"] += self.view.work["memberships"]-before
            return result
        if self.mode == "off":
            result = self.view._first(a, b)
        elif self.direct in ("both", "seed"):
            return False
        else:
            result = self.view._present(a.key, b) or self.view._present(b.key, a)
        self.stats["free_contacts"] += int(result)
        self.stats["explicit_lookups"] += self.view.work["memberships"]-before
        return result

    def strip(self, side, k):
        self.meet.begin(side, self.axes[1-side].slots, self.axes[side].tapes[k], False)
        complete = super().strip(side, k)
        if complete:
            self.meet.end()
        return complete

    def finish(self, complete):
        s = self.stats
        if complete:
            if self.mode in ("defer", "sample") and (
                    s["tail_scans"] > 2*s["dynamic_opt"]
                    or s["tail_scans"] != s["initial_misses"] + s["extra_hits"]
                    or s["tail_scans"] != s["dynamic_opt"] + s["dynamic_savings"]):
                raise ArithmeticError("bad dynamic price")
            if (self.direct in ("both", "seed") and self.mode != "off"
                    and 2*s["calls"] > self.view.paid):
                raise ArithmeticError("unfunded explicit call")
        return super().finish(complete)


class _Rows(_All):
    """Separate row-major control. Retire only exhausted columns. Never probe a free star identity."""
    def _identity(self, graph):
        if not self.star:
            return
        left, right = self.axes
        for i, source in enumerate(left.tapes):
            self.stats["diagonal_tests"] += 1
            target = right.index.get(source.key)
            if target is not None and source.key in graph.nodes:
                self.total += left.mass[i]*right.mass[target]
                self.stats["active_identities"] += 1

    def _prior_mass(self, i, j):
        left, right = self.axes
        tape = right.tapes[j]
        if not tape.done:
            return
        credit = 0
        for v in tape.seen:
            self.stats["projected"] += 1
            k = left.index.get(v, -1)
            if k > i and (not self.star or v != tape.key):
                credit += left.mass[k]
        self.total += credit*right.mass[j]
        self.stats["closed_pairs"] += left.n-i-1
        right.closed[j] = i
        right.remove(j)

    def _full(self, i):
        left, right = self.axes
        tape = left.tapes[i]
        value = 0
        for v in tape.seen:
            self.stats["projected"] += 1
            j = right.index.get(v)
            if (j is not None and right.closed[j] in (None, i)
                    and (not self.star or tape.key != v)):
                value += right.mass[j]
        return value

    def evaluate(self, graph):
        self._identity(graph)
        left, right = self.axes
        if not graph.known:
            self.stats["closed_pairs"] = left.n*right.n
            return self.finish(True)
        for j in range(right.n):
            right.add(j, 0)
        for i, fresh in enumerate(left.tapes):
            self.meet.begin(0, right.slots, fresh, self.star)
            right.slots.start()
            value, remaining = right.weight, right.active
            if self.star:
                self.stats["diagonal_tests"] += 1
                partner = right.index.get(fresh.key)
                if partner is not None and right.closed[partner] is None:
                    value -= right.mass[partner]
            while not fresh.done:
                j = right.slots.take(0)
                if j == right.n:
                    break
                answer = self.claim(i, j)
                if answer is None:
                    return self.finish(False)
                if not answer:
                    value -= right.mass[j]
                remaining -= 1
                self._prior_mass(i, j)
            if fresh.done:
                value = self._full(i)
                self.stats["closed_pairs"] += remaining
            else:
                self.stats["omitted"] += remaining
            self.total += left.mass[i]*value
            self.meet.end()
        return self.finish(True)


def solve(graph, left, right, *, order="ends", guard=(1, 4), inverse=False, star=False,
          cap=None, mode="defer", direct="both", seed=0, roster=Roster):
    """One known predicate, positive paths or row-major identity-aware star, sorted bags."""
    options = dict(mode=mode, direct=direct, picker=Random(seed).randrange,
                   star=star, roster=roster)
    if order == "ends" and not star:
        return _play(graph, left, right, guard, 0, "packed", False, inverse, cap,
                     partial(_All, **options), _Arrivals)
    if order != "row":
        raise ValueError("star requires row order")
    a, b = _factor(left.items()), _factor(right.items())
    return _Rows(graph, a, b, inverse, 0, "packed", cap, _Arrivals, **options).evaluate(graph)
