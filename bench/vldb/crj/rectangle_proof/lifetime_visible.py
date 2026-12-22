"""Online dense peak control. Callback reports payments only after partner commitment."""
from dataclasses import dataclass


@dataclass
class Ticket:
    """local means at purchase a same-axis owner is unfinished."""
    size: int
    local: bool
    arm: int = -1
    rank: int = -1
    generation: int = -1


class _Score:
    """External mass by partner, plus purchases deferred until the next strip."""
    def __init__(self, n):
        self._by_partner = [0]*n
        self._stamp = [-1]*n
        self._local = [0]*n
        self._generation = 0
        self._deferred = 0
        self.total = 0

    def _add(self, ticket, delta):
        rank = ticket.rank
        self._by_partner[rank] += delta
        if ticket.generation == self._generation:
            if self._stamp[rank] != self._generation:
                self._stamp[rank] = self._generation
                self._local[rank] = 0
            self._local[rank] += delta
            self._deferred += delta
        else:
            self.total += delta

    def buy(self, ticket):
        if ticket.local:
            ticket.generation = self._generation
        self._add(ticket, ticket.size)

    def refund(self, ticket, amount):
        self._add(ticket, -amount)

    def finish(self):
        self.total += self._deferred
        self._deferred = 0
        self._generation += 1

    def promote(self, rank):
        if rank < len(self._by_partner):
            held = self._local[rank] if self._stamp[rank] == self._generation else 0
            self.total -= self._by_partner[rank]-held
            self._deferred -= held
            self._by_partner[rank] = 0


def _priced(quote, held, cells, base, tie):
    """An unchosen candidate keeps its quote, even if a shared cost disappears."""
    scores = list(base)
    first = tie if scores[0] == scores[1] else int(scores[0] > scores[1])
    for arm in (first, 1-first):
        cell = cells[arm]
        if held[arm][0] != cell:
            held[arm] = cell, quote(*cell)
        scores[arm] += held[arm][1]
        if arm == first and scores[arm] <= scores[1-arm]:
            return arm
    return tie if scores[0] == scores[1] else int(scores[0] > scores[1])


def schedule(m, n, commit, *, tie=0, blind=False, quote=None, audit=None):
    """Each commit(i,j,arm) returns purchases and drops on this new request.

    A purchase is a fresh Ticket. An update is (ticket, refund).
    arm 0 grows the first unfinished row, 1 the column, -1 a forced corner.
    With ownership hidden only purchase sizes and refunds are needed.
    Optional quote(i,j) gives a nonnegative one-step fee estimate for
    an available candidate in the blind variant. Each is requested at most once.
    """
    if quote is not None and not blind:
        raise ValueError("quotes apply to whole-arm scores only")
    if min(m, n) <= 0 or tie not in (0, 1):
        raise ValueError("nonempty product and a binary tie convention required")
    rows, cols = [0]*m, [0]*n
    scores = _Score(n), _Score(m)
    held = [(None, 0), (None, 0)]
    x = y = peak = live = 0
    for _ in range(m*n):
        left, right = (s.total for s in scores)
        if rows[x] == y:
            arm, i, j = -1, x, y
        else:
            cells = ((x, rows[x]), (cols[y], y))
            if quote is None:
                arm = tie if left == right else int(left > right)
            else:
                arm = _priced(quote, held, cells, (left, right), tie)
            i, j = cells[arm]
        if rows[i] != j or cols[j] != i:
            raise ArithmeticError("partner outside prefix")
        buys, updates = commit(i, j, arm)
        for ticket in buys:
            live += ticket.size
            if arm >= 0:
                ticket.arm, ticket.rank = arm, (j if arm == 0 else i)
                if blind:
                    ticket.local = False
                scores[arm].buy(ticket)
        peak = max(peak, live)
        if audit is not None:
            audit(x, y, i, j, arm, left, right, live)
        for ticket, refund in updates:
            live -= refund
            side, rank = ticket.arm, ticket.rank
            if side < 0 or rank <= (y if side == 0 else x):
                continue
            scores[side].refund(ticket, refund)
        rows[i] += 1
        cols[j] += 1
        if rows[x] == n:
            scores[0].finish()
            x += 1
            scores[1].promote(x)
        if cols[y] == m:
            scores[1].finish()
            y += 1
            scores[0].promote(y)
    return peak
