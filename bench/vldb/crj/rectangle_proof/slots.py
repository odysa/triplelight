"""Independent lifetime-support admissions for finite exact witness bits."""
from collections import Counter, defaultdict

from .fold import Masks


POLICIES = ("reset", "fill", "deficit", "discount", "labels")


def safe_to_fill(ordered, available, remaining, threshold):
    """Can we give the largest pending owner a permanent slot on every future stream?"""
    if not available or not ordered:
        return False
    # The cheapest way to force 'available' additional owners to qualify
    # is to extend the next largest supports, starting new owners at zero.
    needed = available * (threshold + 1) - sum(ordered[1:available + 1])
    return needed > remaining


class Slots:
    """Only the assignments live at reset and all later arrivals count here."""

    def __init__(self, n, policy, width=31):
        if policy not in POLICIES or not 1 <= width <= 31:
            raise ValueError("invalid packing policy")
        self.width = width
        self.remaining = n
        self.threshold = n // (width + 1)
        self.total = Counter()
        self.bits = {}
        self.builds = self.spare = 0
        self._policy = policy

    def consume(self, rank):
        if self.remaining <= 0:
            raise ValueError("column already accounted")
        self.remaining -= 1
        if rank is not None:
            self.total[rank] += 1

    def _grant(self, rank):
        if len(self.bits) >= self.width:
            raise ArithmeticError("no free bit")
        self.bits[rank] = len(self.bits) + 1

    def resolve(self):
        """Grant all mandatory slots before spending any provably safe slack."""
        old = len(self.bits)
        waiting = [i for i in self.total if i not in self.bits]
        for i in sorted(waiting):
            if self.total[i] > self.threshold:
                self._grant(i)
        if self._policy != "reset":
            waiting = sorted((i for i in waiting if i not in self.bits),
                             key=lambda i: (-self.total[i], i))
            while waiting and len(self.bits) < self.width:
                available = self.width - len(self.bits)
                if self._policy == "fill":
                    if self.remaining >= available:
                        break
                elif not safe_to_fill([self.total[i] for i in waiting],
                                      available, self.remaining, self.threshold):
                    break
                self._grant(waiting.pop(0))
                self.spare += 1
        if self.builds == 0 or old != len(self.bits):
            self.builds += 1
        return list(self.bits)[old:]

    def validate(self):
        for rank, count in self.total.items():
            if count > self.threshold and rank not in self.bits:
                raise ArithmeticError("large owner lacks exact bit")


class Remap:
    """Full-grid model. Reconstruct a fresh folded epoch exactly once."""

    def __init__(self, n, policy, *, width=31, deny=False, labels=(), election=None):
        self._n = n
        self._width = width
        self._policy = policy
        self._election = election
        self._deny = deny
        self._started = False
        self._slots = None
        self._prior = None
        self._memo = Masks(n, "fold")
        self._facts = defaultdict(set)
        self._leaves = [0] * n
        self._members = defaultdict(list)
        self._labels = frozenset(labels)
        self._passive = set()
        self._retired = 0

    @property
    def stopped_at(self):
        return None

    def code(self, rank):
        if self._slots is None:
            return rank if rank <= self._width else None
        return self._slots.bits.get(rank)

    def passive(self, j):
        """A permanently proven position has no rank in the rebuilt tree."""
        return j in self._passive

    def mark(self, j, label):
        self._facts[label].add(j)
        self._memo.mark(j, label)

    def change(self, j, rank):
        if j in self._passive:
            return
        prior = self._leaves[j]
        if prior is None or prior and rank:
            raise ArithmeticError("non-monotone owner stream")
        self._leaves[j] = rank
        if self._slots and prior == 0:
            self._slots.consume(rank)
        if rank is None:
            self._memo.change(j, None)
        else:
            self._members[rank].append(j)
            code = self.code(rank)
            if code:
                self._memo.change(j, code)

    def _restart(self):
        self._started = True
        if self._deny:
            return
        self._prior = self._memo.counters()
        self._memo.validate()
        self._observed_retired = self._leaves.count(None)
        if self._policy in ("labels", "discount"):
            self._retired = self._observed_retired
        if self._labels and (self._policy == "labels" or self._policy == "discount"
                             and len(self._labels) == 1):
            # These leaves cannot survive the first-label test even on a
            # future row. Keep their contribution in the ordinary count.
            support = Counter(j for f in self._labels for j in self._facts[f])
            self._passive = {j for j, r in enumerate(self._leaves)
                             if r is not None and support[j] == len(self._labels)}
        size = self._n - len(self._passive) - self._retired
        if self._election is None:
            self._slots = Slots(size, self._policy, self._width)
        else:
            self._slots = self._election.begin(size, self._width)
        self._memo = Masks(self._n, "fold")
        for j, rank in enumerate(self._leaves):
            if j in self._passive:
                self._memo.change(j, None)
                continue
            if rank is None and self._retired:
                self._memo.change(j, None)
                continue
            if rank != 0:
                self._slots.consume(rank)
            if rank is None:
                self._memo.change(j, None)
        for label, leaves in self._facts.items():
            for j in leaves:
                self._memo.mark(j, label)

    def flush(self, rank):
        if not self._started and rank == self._width + 1:
            self._restart()
        if self._slots:
            for i in self._slots.resolve():
                for j in self._members[i]:
                    if j not in self._passive and self._leaves[j] is not None:
                        self._memo.change(j, self._slots.bits[i])

    def successor(self, start, label, reached):
        return self._memo.successor(start, label, (self.code(i) for i in reached if self.code(i)))

    def validate(self):
        self._memo.validate()
        if self._slots:
            self._slots.validate()
            if self._slots.remaining != sum(r == 0 and j not in self._passive
                                            for j, r in enumerate(self._leaves)):
                raise ArithmeticError("unassigned roster mismatch")

    def counters(self):
        result = self._memo.counters()
        if self._prior:
            for field in ("queries", "nodes", "probes", "local", "reuses", "fills", "bits",
                          "cleared", "compactions"):
                result[field] += self._prior[field]
            result["high"] = max(result["high"], self._prior["high"])
        return result

    def slots(self):
        if not self._started:
            return {}
        stats = dict(denied=self._deny, bytes=0, used=0, slack=0, builds=0, discarded=0,
                     retired=0, passive=0, size=0)
        if self._slots:
            shortlist = 128 if self._policy in ("deficit", "discount", "labels") else 0
            stats.update(bytes=8 * self._n + shortlist, used=len(self._slots.bits), slack=self._slots.spare,
                         builds=self._slots.builds, discarded=self._prior["bits"] - self._prior["cleared"])
            stats["retired"] = self._observed_retired
            stats["passive"] = len(self._passive)
            stats["size"] = self._n - self._retired - len(self._passive)
        return {"slot_" + k: v for k, v in stats.items()}
