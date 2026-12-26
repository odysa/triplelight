"""Causal FIFO policy. Adjacency is available through a paid reader and optional degree."""

from bisect import bisect_right
from collections import deque
from dataclasses import dataclass

from .graph import natural, require


class _Cursor:
    def __init__(self, root):
        self.root = root
        self.queue = deque([root])
        self.arrivals = set()
        self.previous = self.offset = 0

    def copy(self):
        other = _Cursor(self.root)
        other.queue = self.queue.copy()
        other.arrivals = self.arrivals.copy()
        other.previous, other.offset = self.previous, self.offset
        return other

    def key(self):
        return self.queue[0], self.previous

    def push(self, child):
        if not child:
            self.queue.popleft()
            self.offset = 0
        else:
            self.offset += 1
            if child not in self.arrivals:
                self.arrivals.add(child)
                if child != self.root:
                    self.queue.append(child)
        self.previous = child

    def drain(self, closed):
        while self.queue and not self.previous and self.queue[0] in closed:
            self.queue.popleft()


def _reader(batch, mode):
    outgoing, incoming = batch.adjacency()

    def read(opposite, cursor):
        head, last = cursor.key()
        row = (incoming if opposite else outgoing).get(head, ())
        i = bisect_right(row, last)
        require(i == cursor.offset, "out of FIFO order")
        return row[i] if i < len(row) else 0

    def at_end(cursor, opposite):
        allowed = ("degree", "hybrid") if opposite else ("closure", "hybrid")
        require(mode in allowed, "unpermitted END hint")
        row = (incoming if opposite else outgoing).get(cursor.queue[0], ())
        return cursor.offset == len(row)

    return read, at_end


@dataclass(frozen=True)
class Replay:
    cost: int
    answers: tuple
    observations: tuple
    late_arrivals: int
    end_hints: int


def run(batch, meeting, p, q, first, mode="coin"):
    """Replay a global orientation coin. 'queue' uses only certified nonexhaustion."""
    require(type(first) is bool and type(meeting) is bool, "switch")
    require(mode in ("coin", "queue", "degree", "closure", "hybrid"), "information model")
    require(all(natural(x) and x for x in (p, q)), "bad price")
    read, at_end = _reader(batch, mode)
    order = tuple(dict.fromkeys(batch.roots))
    opposite = _Cursor(batch.goal)
    missing = set(order)
    closed, old, answers, observations = set(), {}, {}, []
    selected = reverse = late = hints = 0
    finished = False

    def positive(cursor):
        return (batch.goal in cursor.arrivals or cursor.root in opposite.arrivals or
                (meeting and not cursor.arrivals.isdisjoint(opposite.arrivals)))

    def free_tail(cursor, later):
        if not opposite.queue:
            return True
        retained = closed
        if not positive(cursor):
            trial = cursor.copy()
            trial.drain(closed)
            if trial.queue:
                return False
            if trial.root != batch.goal:
                retained = closed | {trial.root} | trial.arrivals
        return all(x in retained or x in opposite.arrivals for x in later)

    def lead_f(cursor, later):
        nonlocal hints
        key = cursor.key()
        live = 1 + sum(x in missing and x not in closed for x in later)
        observations.append((len(missing), len(opposite.queue), key not in old, live))
        if key in old:
            trial = cursor.copy()
            trial.push(old[key])
            return free_tail(trial, later)
        if mode in ("closure", "hybrid") and live > 1:
            # At least one other demand still needs a proof. A positive F
            # event cannot retire it. First try a hypothetical list end.
            trial = cursor.copy()
            trial.push(0)
            if not free_tail(trial, later):
                return False
            hints += 1
            return at_end(cursor, False)
        if mode in ("coin", "closure"):
            return first
        if len(opposite.queue) == 1:
            if mode == "queue":
                return first
            hints += 1
            if at_end(opposite, True):
                return False
        # A non-final R cannot settle every original demand from R alone
        # if two are missing or if its increasing tail has passed this root.
        if len(missing) > 1 or opposite.previous >= cursor.root:
            return True
        return first

    for ordinal, root in enumerate(order):
        f = _Cursor(root)
        while opposite.queue and not positive(f):
            f.drain(closed)
            if not f.queue:
                if root != batch.goal:
                    closed.add(root)
                    closed.update(f.arrivals)
                break
            require(not finished, "work after terminal decision")
            key = f.key()
            price = p + int(key not in old) * q
            gap = selected + price - (reverse + p + q)
            if gap:
                actions = "RF" if gap > 0 else "F"
            else:
                actions = "FR" if lead_f(f, order[ordinal + 1:]) else "RF"
            for index, action in enumerate(actions):
                if action == "F":
                    selected += price
                    child = read(False, f)
                    require(old.setdefault(key, child) == child, "posting changed")
                    f.push(child)
                else:
                    reverse += p + q
                    child = read(True, opposite)
                    opposite.push(child)
                    if child in missing:
                        late += int(child in answers)
                        missing.remove(child)
                if not gap and not index and free_tail(f, order[ordinal + 1:]):
                    finished = True
                    break
                if gap > 0 and action == "R" and (not opposite.queue or positive(f)):
                    break
        answers[root] = positive(f)
    require(missing == set(order) - opposite.arrivals, "retired arrival lost")
    require(hints <= min(len(old), reverse // (p + q)) + 1, "hint bill")
    return Replay(selected + reverse, tuple(answers[x] for x in batch.roots),
                  tuple(observations), late, hints)
