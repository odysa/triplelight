"""Fixed-stream offer prices and two finite-seed witness-slot policies."""
from collections import Counter, defaultdict
from fractions import Fraction
from math import comb
from random import Random

from .slots import safe_to_fill
from .volunteer import overflow, volunteer


SEEDED = ("offers", "offers+", "positions", "positions+")


class Election:
    """Attach to a single full-grid replay. In price mode never hide an owner."""

    def __init__(self, mode, scale=Fraction(13, 10), *, seed=0):
        if mode not in ("price", *SEEDED):
            raise ValueError("invalid bit election")
        self.mode = mode.rstrip("+")
        self._fill = mode.endswith("+")
        self._scale = scale
        self._rng = Random(seed)
        self.active = False
        self.queries = Counter()
        self.cutoffs = {}
        self.updates = []
        self.windows = []
        self._batch = []
        self.cost = self.uniform = self.bound = Fraction(0)

    def begin(self, population, width):
        if self.active or not 1 <= width < population:
            raise ValueError("expected one overflow and a nonempty roster")
        self.active = True
        self.n, self.width = population, width
        self.threshold = self._scale * Fraction(population, 4 * width)
        self.remaining = population
        self._draws = width
        self._changed = Counter()
        self._sizes = Counter()
        self._eligible = set()
        self._offers = {}
        self._selected = defaultdict(Fraction)
        self.bits = {}
        self.builds = self.spare = self.coins = 0
        return self

    def consume(self, rank):
        if self.remaining <= 0:
            raise ArithmeticError("assignment out of budget")
        if self.mode == "positions" and self._draws:
            self.coins += 1
            if self._rng.randrange(self.remaining) < self._draws:
                self._draws -= 1
                if rank is not None:
                    self._eligible.add(rank)
        if rank is not None:
            self._changed[rank] += 1
        if self.mode == "price":
            self._batch.append(rank)
        self.remaining -= 1

    def _admit(self, rank, old, size):
        if self.mode == "price":
            p = volunteer(size, self.threshold)
            if p:
                before = self._offers.get(rank, 0)
                rivals = [q for i, q in self._offers.items() if i != rank]
                self._selected[rank] += (p - before) * (1 - overflow(rivals, self.width))
                self._offers[rank] = p
            return False
        # Keep the same potential candidates even after optional grants.
        if self.mode == "offers" and rank not in self._eligible and size > self.threshold:
            # Conditional on having made no earlier offer at support old.
            reject = Fraction(max(old, self.threshold), size)
            self.coins += 1
            if self._rng.randrange(reject.denominator) >= reject.numerator:
                self._eligible.add(rank)
        return rank in self._eligible and rank not in self.bits and len(self.bits) < self.width

    def _fill_vacant(self, granted):
        slots = self.width - len(self.bits)
        if not slots:
            return
        limit = int(self.threshold)
        if self.mode == "positions" and self._draws >= slots:
            return
        if self.mode == "offers" and self.remaining >= slots * (limit + 1):
            return
        waiting = sorted((i for i in self._sizes if i not in self.bits),
                         key=lambda i: (-self._sizes[i], i))
        while waiting and slots:
            if self.mode == "positions":
                if self._draws >= slots:
                    break
            else:
                sizes = [min(limit, self._sizes[i]) for i in waiting[:slots + 1]]
                if not safe_to_fill(sizes, slots, self.remaining, limit):
                    break
            rank = waiting.pop(0)
            self.bits[rank] = len(self.bits) + 1
            self.spare += 1
            slots -= 1
            granted.append(rank)

    def resolve(self):
        granted = []
        for rank, delta in sorted(self._changed.items()):
            old = self._sizes[rank]
            size = old + delta
            self.updates.append((rank, size))
            if self._admit(rank, old, size):
                self.bits[rank] = len(self.bits) + 1
                granted.append(rank)
            self._sizes[rank] = size
        self._changed.clear()
        if self._fill:
            self._fill_vacant(granted)
        if self.mode == "price":
            self.windows.append((tuple(self._batch), Counter()))
            self._batch.clear()
        self.builds += int(not self.builds or bool(granted))
        return granted

    def missed(self, row, rank):
        if not self.active or rank in self.bits or not self._sizes[rank]:
            raise ArithmeticError("a reached exact bit escaped the joint lookup")
        if self.mode == "price":
            self.windows[-1][1][rank] += 1
            x = self._sizes[rank]
            self.cost += 1 - self._selected[rank]
            self.uniform += Fraction(comb(self.n - x, self.width), comb(self.n, self.width))
            self.cutoffs.setdefault((row, rank), (x, 1 - self._selected[rank]))
        self.queries[row, rank] += 1

    def reprice(self, trial):
        """Run a sampled policy on just the immutable opportunities between updates."""
        if self.mode != "price" or trial.mode == "price":
            raise ValueError("need one price trace and one seeded policy")
        trial.begin(self.n, self.width)
        cost = 0
        for updates, available in self.windows:
            for rank in updates:
                trial.consume(rank)
            trial.resolve()
            cost += sum(count for rank, count in available.items() if rank not in trial.bits)
        trial.validate()
        return cost

    def validate(self):
        if set(self.bits.values()) != set(range(1, len(self.bits) + 1)) or len(self.bits) > self.width:
            raise ArithmeticError("invalid bit positions")
        if self.mode == "price":
            self.bound = Fraction(0)
            for key, (size, failure) in self.cutoffs.items():
                if self.queries[key] > size:
                    raise ArithmeticError("owner fact had too many future positions")
                self.bound += size * failure
            if self.cost > self.bound or sum(self._selected.values()) > self.width:
                raise ArithmeticError("expected charge or width exceeded")
