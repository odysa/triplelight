"""Grouped exception sweep with exhausted rows and columns removed in place."""
from collections import Counter, OrderedDict
from dataclasses import dataclass

from .contacts import credit
from .reserve import GroupedResult, _factor, _Limit, _Product, _UNOPENED


@dataclass
class Retired(GroupedResult):
    closed_rows: int = 0
    closed_columns: int = 0
    forward_pairs: int = 0
    future_pairs: int = 0
    replaced_pairs: int = 0
    negative_pairs: int = 0


class _Buckets:
    def __init__(self, right, columns):
        self._groups = OrderedDict()
        self._owners = {}
        self.mass = 0
        for t, cursor in right.items():
            label = cursor.first
            if label is None or label is _UNOPENED:
                continue
            self._owners[t] = label
            self._groups.setdefault(label, OrderedDict())[t] = columns[t]
            self.mass += columns[t]

    def drop(self, t):
        label = self._owners.pop(t)
        members = self._groups[label]
        self.mass -= members.pop(t)
        if not members:
            del self._groups[label]

    def includes(self, t):
        return t in self._owners

    def exceptions(self, s, f, plus, meeting):
        for label, group in self._groups.items():
            if label == s or meeting and label == f:
                continue
            for t in group:
                if t != f and (plus or t != s):
                    yield t


class _Logged(_Product):
    def __init__(self, *args, trace, decisions):
        super().__init__(*args)
        self._trace = trace
        self._decisions = decisions
        if trace is not None:
            self._ids = {cursor: (i, v) for i, side in enumerate((self._left, self._right))
                         for v, cursor in side.items()}

    def _decide(self, s, t):
        verdict = super()._decide(s, t)
        if self._decisions is not None:
            self._decisions.append((s, t, verdict))
        return verdict

    def _advance(self, cursor):
        v = super()._advance(cursor)
        if self._trace is not None:
            self._trace.append((*self._ids[cursor], v, cursor.done))
        return v


class _Sweep(_Logged):
    def _roster(self, columns, opened):
        return _Buckets(self._right, columns), ()

    def _certificate(self, rows, columns):
        if self._active is None:
            return None
        stats = self._result
        opened = {s: i for i, (s, cursor) in enumerate(self._left.items())
                  if cursor.first is not _UNOPENED and cursor.first is not None}
        # The live prelude settled every unopened row entirely in reverse.
        untouched = {s for s, cursor in self._left.items() if cursor.first is _UNOPENED}
        mass = Counter()
        if untouched:
            for t, cursor in self._right.items():
                for s in cursor.reached:
                    if s in untouched and (self._plus or s != t):
                        mass[s] += columns[t]
        prepaid = Counter()
        active, complete = self._roster(columns, opened)

        def close(t, rank):
            stats.closed_columns += 1
            for v in self._right[t].reached:
                if opened.get(v, -1) > rank and (self._plus or t != v):
                    stats.future_pairs += 1
                    prepaid[v] += 1
                    mass[v] += columns[t]

        for t in complete:
            close(t, -1)
            active.drop(t)
        for s, rank in opened.items():
            row = self._left[s]
            meeting = self._model == "meeting" or self._model == "first" and row.first not in self._domain
            mass[s] += active.mass
            if not self._plus and active.includes(s):
                mass[s] -= columns[s]
            remove = []
            for t in active.exceptions(s, row.first, self._plus, meeting):
                stats.explicit += 1
                if not self._decide(s, t):
                    stats.negative_pairs += 1
                    mass[s] -= columns[t]
                column = self._right[t]
                if column.done:
                    remove.append(t)
                    close(t, rank)
                if row.done:
                    stats.closed_rows += 1
                    stats.replaced_pairs += prepaid[s]
                    mass[s] = 0
                    for v in row.reached:
                        if v in columns and (self._plus or s != v):
                            mass[s] += columns[v]
                            stats.forward_pairs += 1
                    break
            # The current row has seen each inspected column just once.
            # Delaying erasure until it ends leaves no iterator invalidation.
            for t in remove:
                active.drop(t)
        total = 0
        for s, weight in rows.items():
            if not self._plus and s in self._graph.nodes:
                mass[s] += columns.get(s, 0)
            if mass[s] < 0:
                raise ArithmeticError("negative contribution after retirement")
            total = credit(total, weight, mass[s])
        return total


def _run(runner, stats, graph, sources, targets, *, model, plus=True, inverse=False,
         transpose=None, budget=None, trace=None, decisions=None, **options):
    if model not in ("first", "meeting", "direct"):
        raise ValueError("unknown proof family")
    if budget is not None and (type(budget) is not int or budget < 0):
        raise ValueError("invalid event budget")
    rows, columns = _factor(sources), _factor(targets)
    if transpose is None:
        transpose = len(rows) < len(columns)
    if transpose:
        rows, columns, inverse = columns, rows, not inverse
    if not rows or not columns:
        stats.count = 0
        return stats
    product = runner(graph, rows, columns, plus, inverse, model, stats, budget,
                     trace=trace, decisions=decisions, **options)
    try:
        product.prepare(rows, columns, "groups")
        stats.count = product.count(rows, columns)
    except _Limit:
        stats.failure = "budget"
    except OverflowError:
        stats.failure = "overflow"
    return stats


def evaluate(graph, sources, targets, *, model="meeting", plus=True, inverse=False,
             transpose=None, budget=None, trace=None, decisions=None, retire=True):
    """Run the live-anchor policy, optionally recording ordered private deliveries."""
    runner, stats = (_Sweep, Retired()) if retire else (_Logged, GroupedResult())
    return _run(runner, stats, graph, sources, targets, model=model, plus=plus, inverse=inverse,
                transpose=transpose, budget=budget, trace=trace, decisions=decisions)
