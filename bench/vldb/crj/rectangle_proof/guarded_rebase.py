"""Recover every current half-cover after negative column closures."""
from .guarded_epoch import Epoch
from .guarded_retired import Retired, Roster, _empty


class _Book(Roster):
    light = True
    cutoff = 0

    def __init__(self, tapes, factor, stats, budget, encoding):
        if budget != len(tapes)//2:
            raise ValueError("the rebase policy uses the current half threshold")
        self._roster(factor, stats)
        self.tapes, self.encoding = tapes, encoding
        self.width = len(tapes)
        self._reset()

    def _reset(self):
        self.epoch = None
        if self.width > self.cutoff:
            slots = self.slots if self.active is None else [self.slots[i] for i in self.active]
            self.epoch = Epoch(self.tapes, slots, self.s, self.encoding, light=self.light)

    @property
    def exact(self):
        return self.epoch.exact if self.epoch else {}

    @property
    def need(self):
        return (self.width+1)//2

    def witness(self, v):
        self.s["offer_probes"] += 1
        entry = self.exact.get(v)
        if entry is not None and entry[0] >= self.need:
            return entry[1]
        return None

    def insert(self, tape, v):
        if self.epoch is None:
            self.s["inactive_insertions"] += 1
        else:
            self.epoch.insert(tape, v)

    def retire(self, tape):
        self._close(tape)
        self.width -= 1
        if self.epoch is None:
            return
        if self.width <= self.cutoff or self.width*2 <= self.epoch.q:
            self.s["epoch_exits"] += 1
            self._reset()
        else:
            self.epoch.retire(tape)


class _All(_Book):
    light = False


class _Large(_Book):
    cutoff = 63


class _Lease:
    """A suspended settlement needs only its mask and old ordinal translation."""
    def __init__(self, book, mask):
        self.mask = mask
        self.slots = book.epoch.slots
        self.tapes = book.tapes
        self.s = book.s
        self.count = mask.count

    def __iter__(self):
        for rank in self.mask:
            slot = self.slots[rank]
            self.s["carried_tests"] += 1
            if not _empty(self.tapes[slot.owner]):
                yield slot.rank
            else:
                self.s["carried_expired"] += 1


class Rebase(Retired):
    tracker = _Book

    def updated(self, side, tape, vertex, owner, fresh):
        restart = self.support and side and vertex is None and _empty(tape)
        before = self.s["epoch_exits"] if restart else None
        super().updated(side, tape, vertex, owner, fresh)
        if restart:
            self.s["carried_resets"] += int(self.stop and self.s["epoch_exits"] != before)
            if not self.stop:
                self.held = None
                for v in self.support.exact:
                    self.s["rescored"] += 1
                    self._consider(v, True)

    def _suffix(self, f, col):
        debt = super()._suffix(f, col)
        if debt is None:
            return None
        mask, start = debt
        return _Lease(self.support, mask), start


class FullReplay(Rebase):
    tracker = _All


class Bounded(Rebase):
    """Use only the negative roster once fewer than 64 classes remain."""
    tracker = _Large
