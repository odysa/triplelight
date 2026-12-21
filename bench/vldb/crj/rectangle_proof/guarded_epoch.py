"""Verify current half-cover labels from a small set of replayable tapes."""
from .guarded_mask import Mask
from .guarded_retired import _empty
from .guarded_support import Tracker


def _small(items, stats):
    # Comparison upper bound for insertion sort on a group of at most five.
    stats["select_bound"] += len(items)*(len(items)-1)//2
    return sorted(items)


def _order(items, k, stats):
    if len(items) <= 5:
        return _small(items, stats)[k]
    medians = []
    for i in range(0, len(items), 5):
        group = _small(items[i:i+5], stats)
        medians.append(group[len(group)//2])
    pivot = _order(medians, len(medians)//2, stats)
    low, high = [], []
    stats["select_bound"] += 2*len(items)
    for item in items:
        if item < pivot:
            low.append(item)
        elif item > pivot:
            high.append(item)
    if k == len(low):
        return pivot
    if k < len(low):
        return _order(low, k, stats)
    return _order(high, k-len(low)-1, stats)


def _light(tapes, classes, skip, stats):
    # Break equal-length ties by the first live ordinal, never by owner ID.
    prices = [(len(tapes[k].seen), ids[0], k) for k, ids in classes.items()]
    stats["header_tests"] += len(prices)
    if skip:
        stats["length_tests"] += len(prices)
        positive = [row for row in prices if row[0]]
        if len(positive) <= skip:
            stats["empty_selections"] += 1
            stats["length_tests"] += len(prices)
            zeros = [row for row in prices if not row[0]]
            prices = zeros[:len(prices)-skip]
            return {k: tapes[k] for _, _, k in prices}
        top = _order(positive, len(positive)-skip, stats)
        stats["select_bound"] += len(prices)
        prices = [row for row in prices if row < top]
    return {k: tapes[k] for _, _, k in prices}


class Epoch(Tracker):
    """The anchor subset is frozen. Exact support counts use all live classes."""
    def __init__(self, tapes, slots, stats, encoding, *, light):
        classes = {}
        for i, slot in enumerate(slots):
            classes.setdefault(slot.owner, []).append(i)
        q = len(classes)
        skip = q//8 if light else 0
        anchors = _light(tapes, classes, skip, stats)
        need = (q+3)//4-skip
        super().__init__("sketch", anchors, classes, stats, q-need)
        self.all, self.slots, self.encoding = tapes, slots, encoding
        self.active, self.width = q, len(slots)
        self.words = 0
        self.s["epochs"] += 1
        self.s["epoch_classes"] += q
        self.s["epoch_slots"] += len(slots)
        self.prime()

    def _holes(self, v):
        for i, slot in enumerate(self.slots):
            self.s["retirement_tests"] += 1
            t = self.all[slot.owner]
            if not _empty(t):
                self.s["slot_memberships"] += 1
                if v not in t.seen:
                    yield i

    def _save(self, v, support, code):
        # Before qualification the integer code counts represented slots.
        if isinstance(code, int) and 2*support >= self.active:
            missing = self.width-code
            it = self._holes(v) if missing else ()
            code = Mask(len(self.slots), missing, it, self.s, mode=self.encoding)
            self.words += code.words
            self.s["epoch_payload"] = max(self.s["epoch_payload"], self.words)
            self.s["mask_entries"] += 1
            self.s["mask_initial"] += missing
        self.exact[v] = support, code
        self.s["owner_writes"] += 1
        self.s["owner_records"] = max(self.s["owner_records"], len(self.exact))

    def _promote(self, v):
        self.s["nominated"] += 1
        self.s["promotion_headers"] += self.q
        count = width = 0
        for key, ids in self.classes.items():
            self.s["retirement_tests"] += 1
            t = self.all[key]
            if not _empty(t):
                self.s["support_memberships"] += 1
                if v in t.seen:
                    count += 1
                    width += len(ids)
        self._save(v, count, width)

    def _update(self, v, key, prior):
        count, code = prior
        ids = self.classes[key]
        self.s["support_ranks"] += 1
        if isinstance(code, int):
            code += len(ids)
        else:
            for i in ids:
                code.erase(i)
        self._save(v, count+1, code)

    def insert(self, tape, v):
        self.s["anchor_tests"] += 1
        if tape.key in self.tapes:
            super().insert(tape, v)
        else:
            self.s["nonanchor"] += 1
            prior = self.exact.get(v)
            if prior is not None:
                self._update(v, tape.key, prior)

    def retire(self, tape):
        ids = self.classes[tape.key]
        self.active -= 1
        self.width -= len(ids)
        for v, (count, code) in self.exact.items():
            self.s["retirement_entries"] += 1
            self.s["retirement_memberships"] += 1
            if v in tape.seen:
                count -= 1
                if isinstance(code, int):
                    code -= len(ids)
            elif isinstance(code, Mask):
                for i in ids:
                    code.erase(i)
            self._save(v, count, code)
