"""A paired schedule with a moving ordinary front and descending speculative tail."""
from collections import Counter

from .debt_bfs import _Tape, _View
from .reserve import MAX, _factor
from .strip_index import Links, Packed, Suffix
from .strip_meet import ArrivalTape, Meetings


_PENDING = object()


class _Axis:
    def __init__(self, tapes, weights, slots, width, stats):
        self.tapes, self.n = tapes, len(tapes)
        self.entries, self.index = weights, {key: i for i, key in enumerate(weights)}
        self.mass = list(weights.values())
        self.closed = [None] * self.n
        self.masks = [0] * self.n
        self.weight = self.active = self.used = 0
        self.slots = slots(self.n, width, stats)
        self.suffix = None
        self.progress = None

    def init_suffix(self):
        self.suffix = Suffix(self.tapes, self.mass)
        self.progress = [0] * self.n

    def promote(self, label, bit, stats):
        for i in range(self.used):
            if self.closed[i] is None:
                stats["mask_tests"] += 1
                if label in self.tapes[i].seen:
                    self.refresh(i, self.masks[i] | bit)

    def refresh(self, i, mask):
        self.slots.change(i, self.masks[i], mask)
        self.masks[i] = mask

    def add(self, i, mask):
        self.slots.change(i, None, mask)
        self.masks[i] = mask
        self.active += 1
        self.weight += self.mass[i]

    def remove(self, i):
        self.slots.change(i, self.masks[i], None)
        self.active -= 1
        self.weight -= self.mass[i]

    def replace(self, tape, k, stats):
        total = 0
        for v in tape.seen:
            j = self.index.get(v)
            stats["projected"] += 1
            if j is not None and j < k and self.closed[j] in (None, k):
                total += self.mass[j]
        return total


class _Run:
    def __init__(self, graph, left, right, inverse, width, layout, cap, join, *, slots=None):
        self.stats = Counter(calls=0, paused=0, omitted=0, closed_pairs=0, stripe_pairs=0)
        self.meet = join(width, self.stats) if join else None

        def tape(side, rank, key):
            stream = graph.stream(side ^ int(inverse), key)
            if self.meet:
                return ArrivalTape(key, stream, self.meet, side, rank)
            return _Tape(key, stream)

        self.view = _View([[tape(d, i, key) for i, key in enumerate(keys)]
                           for d, keys in enumerate((left, right))])
        ctor = slots or (Links if layout == "links" else Packed)
        self.axes = [_Axis(tapes, weights, ctor, width, self.stats)
                     for tapes, weights in zip(self.view.axes, (left, right))]
        self.selected = []
        self.width = width
        self.cap = cap
        self.total = 0
        self.common = self.inserted = 0
        self.cut = None
        self.verdicts = {}

    def round(self, i, j):
        arrivals = self.view.round(i, j)
        while self.meet and len(self.selected) < len(self.meet.labels):
            self.promote(self.meet.labels[len(self.selected)])
        return arrivals

    def known(self, i, j, a, b):
        if not self.meet or self.meet.overflow:
            return self.view._first(a, b)
        return (self.view._present(a.key, b) or self.view._present(b.key, a)
                or self.meet.ready(i, j) or self.mask(a) & self.mask(b))

    def claim(self, i, j, stop=None, resume=False):
        view = self.view
        a, b = view.axes[0][i], view.axes[1][j]
        self.stats["calls"] += 1
        if not resume:
            self.stats["proof_tests"] += 1
            if self.known(i, j, a, b):
                return True
            if a.done or b.done:
                return False
        while True:
            if stop is not None and view.paid + 2 > stop:
                self.stats["paused"] += 1
                return _PENDING
            if self.cap is not None and view.paid + 2 > self.cap:
                return None
            x, y = self.round(i, j)
            self.stats["proof_tests"] += 1
            if x == b.key or y == a.key or view._present(x, b) or view._present(y, a):
                return True
            if a.done or b.done:
                return False

    def mask(self, tape):
        self.stats["mask_tests"] += len(self.selected)
        return sum(1 << i for i, v in enumerate(self.selected) if v in tape.seen)

    def nominate(self, i):
        if self.meet or len(self.selected) == self.width:
            return
        f, r = self.axes
        a, b = f.tapes[i], r.tapes[i]
        if self.mask(a) & self.mask(b):
            return
        small, large = (a, b) if len(a.seen) <= len(b.seen) else (b, a)
        self.stats["nomination_tests"] += len(small.seen)
        v = min((x for x in small.seen if x in large.seen), default=None)
        if v is not None:
            self.promote(v)

    def promote(self, v):
        bit = 1 << len(self.selected)
        self.selected.append(v)
        for axis in self.axes:
            axis.promote(v, bit, self.stats)

    def release(self, side, i, k):
        axis, other = self.axes[side], self.axes[1-side]
        tape = axis.tapes[i]
        if tape.done:
            self.stats["exhausted"] += 1
            self.stats["projected"] += len(tape.seen)
            value = sum(other.entries[v] for v in tape.seen if other.index.get(v, -1) > k)
        elif other.suffix is not None and k+1 < other.n:
            ok, axis.progress[i] = other.suffix.covers(tape, k, axis.progress[i], self.stats)
            if not ok:
                return False
            self.stats["saturated"] += 1
            value = other.suffix.mass[k+1]
        else:
            return False
        self.total += axis.mass[i] * value
        self.stats["closed_pairs"] += max(0, other.n-k-1)
        axis.closed[i] = k
        return True

    def remainder(self, side, k, j):
        axis, other = self.axes[side], self.axes[1-side]
        ok, axis.progress[k] = other.suffix.covers(
            axis.tapes[k], j, axis.progress[k], self.stats
        )
        return ok

    def candidate(self, other, tape):
        return other.slots.take(self.mask(tape))

    def strip(self, side, k):
        axis, other = self.axes[side], self.axes[1-side]
        tape = axis.tapes[k]
        remaining, value = other.active, other.weight
        other.slots.start()
        while not tape.done:
            j = self.candidate(other, tape)
            if j == other.n:
                break
            before = len(self.selected)
            verdict = self.claim(j, k) if side else self.claim(k, j)
            if verdict is None:
                return False
            remaining -= 1
            if not verdict:
                value -= other.mass[j]
            if self.release(1-side, j, k):
                other.remove(j)
            else:
                other.refresh(j, self.mask(other.tapes[j]))
            if (other.suffix is not None and remaining and not tape.done
                    and self.remainder(side, k, j)):
                # Empty opening roles already left the active list.
                self.stats["stripe_pairs"] += remaining
                remaining = 0
                break
            if len(self.selected) > before:
                other.slots.start(j+1)
        if tape.done:
            value = other.replace(tape, k, self.stats)
            self.stats["closed_pairs"] += remaining
        else:
            self.stats["omitted"] += remaining
        self.total += axis.mass[k] * value
        return True

    def corner(self, k):
        if k < min(axis.n for axis in self.axes):
            if k in self.verdicts:
                verdict = self.verdicts.pop(k)
            else:
                # Both strips can have advanced a partially probed corner.
                verdict = self.claim(k, k)
                if verdict is None:
                    return False
                if verdict:
                    self.nominate(k)
            if verdict:
                self.total += self.axes[0].mass[k] * self.axes[1].mass[k]
        for side, axis in enumerate(self.axes):
            if k < axis.n:
                if not self.release(side, k, k):
                    axis.add(k, self.mask(axis.tapes[k]))
                axis.used += 1
        return True

    def finish(self, complete):
        cells = self.axes[0].n * self.axes[1].n
        if self.meet:
            self.stats["sparse_pairs"] = len(self.meet.known)
            if self.stats["emissions"] > self.stats["incidences"]:
                raise ArithmeticError("uncharged light meeting")
        if complete:
            coverage = (self.stats["calls"] - self.stats["paused"] + self.stats["omitted"]
                        + self.stats["closed_pairs"] + self.stats["stripe_pairs"])
            if cells != coverage or self.verdicts:
                raise ArithmeticError("missing or duplicate payments")
            if not 0 <= self.total <= MAX:
                raise OverflowError("COUNT outside the projected contract")
        return dict(count=self.total if complete else None, paid=self.view.paid, common=self.common,
                    early=self.inserted, cut=self.cut, labels=self.selected, **self.stats,
                    **self.view.work)


def solve(graph, left, right, *, guard=(1, 4), width=2, layout="links", suffix=False,
          inverse=False, cap=None, compressed=False):
    """Only a known single predicate plus on ascending positive-weight bags."""
    return _play(graph, left, right, guard, width, layout, suffix, inverse, cap,
                 _Run, Meetings if compressed else None)


def _play(graph, left, right, guard, width, layout, suffix, inverse, cap, runner, join):
    a, b = guard
    if b <= 0 or not 0 <= a <= b or not graph.known:
        raise ValueError("invalid guard or predicate")
    if layout not in ("links", "packed") or not 0 <= width <= (2 if layout == "links" else 6):
        raise ValueError("unsupported directory layout")
    left, right = _factor(left.items()), _factor(right.items())
    job = runner(graph, left, right, inverse, width, layout, cap, join)
    n, m = len(left), len(right)
    tail = min(n, m) - 1
    if tail < 0:
        return job.finish(True)
    for i in range(tail+1):
        if cap is not None and job.view.paid + 2 > cap:
            return job.finish(False)
        job.round(i, i)
    if suffix:
        for axis in job.axes:
            axis.init_suffix()
    if not job.corner(0):
        return job.finish(False)
    pending = False
    for k in range(1, max(n, m)):
        if job.cut is None:
            job.common = job.view.paid - job.inserted
            limit = job.common + job.common*a//b
            while tail >= k and job.view.paid + 2 <= limit:
                before = job.view.paid
                verdict = job.claim(tail, tail, stop=limit, resume=pending)
                job.inserted += job.view.paid - before
                if verdict is None:
                    return job.finish(False)
                pending = verdict is _PENDING
                if pending:
                    break
                job.verdicts[tail] = verdict
                if verdict:
                    job.nominate(tail)
                tail -= 1
            if tail <= k:
                job.cut = k
        for side, axis in enumerate(job.axes):
            if k < axis.n and not job.strip(side, k):
                return job.finish(False)
        if not job.corner(k):
            return job.finish(False)
    if job.cut is None:
        job.cut, job.common = 1, job.view.paid
    return job.finish(True)
