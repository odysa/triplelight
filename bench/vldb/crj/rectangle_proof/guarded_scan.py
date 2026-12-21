"""Direct replay of the selected and combined forward-first guarded schedules."""
from collections import Counter

from .guarded_graph import MAX, Product, RoleGraph, checked


def capacity(n):
    if not n:
        return 0
    if n <= 3:
        return 3
    c = 7
    while c < n:
        c *= 2
    return c


class Tape:
    def __init__(self, key):
        self.key = key
        self.seen, self.first = {}, {}
        self.generation = 0
        self.last = self.stream = None
        self.done = False

    def has(self, goal, stats):
        stats["horizon_probes"] += 1
        origin = self.first.get(goal.owner)
        if origin is None:
            return False
        if origin == self.generation:
            stats["comparisons"] += 1
            return self.last >= goal.literal
        return True


class Search:
    def __init__(self, graph, left, right, *, star, projection, meeting, combined=True):
        self.s = Counter(calls=0, starts0=0, starts1=0, reused=0, comparisons=0,
                         events=0, ends=0, meetings=0, cells=0)
        self.scene = RoleGraph(graph, projection)
        self.p = Product(self.scene, left, right, star, self.s)
        self.total, self.log = self.p.identity, []
        self.meeting, self.combined = meeting, combined
        self.tapes = [{owner: Tape(owner) for owner in axis.mass} for axis in self.p.axes]
        self.s["tape_slots"] = sum(map(len, self.tapes))
        self.active = self.p.enabled
        self.safe = max(self.p.a.mass.values(), default=0)*max(self.p.b.mass.values(), default=0) <= MAX
        self.s["max_tests"] = self.s["tape_slots"] if combined else 0

    def _open(self, side, t):
        if t.stream is None:
            t.stream = self.scene.stream(side, t.key)
            self.s["starts"+str(side)] += 1

    def _advance(self, side, tape, row, col):
        self._open(side, tape)
        v, owner, tape.done = next(tape.stream)
        self.s["events"] += 1
        self.log.append((row.rank, col.rank, side, v, tape.done))
        if v is None:
            tape.generation += 1
            self.s["ends"] += 1
            self.updated(side, tape, None, None, False)
            return None
        tape.last = v
        wanted = True
        if self.combined:
            self.s["tested"] += 1
            wanted = owner in self.p.axes[1-side].by_owner
            self.s["rejected"] += int(not wanted)
        fresh_owner = None
        if wanted:
            self.s["first_probes"] += 1
            if owner not in tape.first:
                fresh_owner = owner
                tape.first[owner] = tape.generation
                self.s["first_insertions"] += 1
        fresh = self.meeting and v not in tape.seen
        if fresh:
            self.s["positive_entries"] += 1
            tape.seen[v] = None
        self.updated(side, tape, v, fresh_owner, fresh)
        return v if fresh else None

    def updated(self, side, tape, vertex, owner, fresh):
        pass

    def _member(self, v, tape):
        if v is None:
            return False
        self.s["meet_probes"] += 1
        return v in tape.seen

    def claim(self, row, col, prechecked=False):
        self.s["calls"] += 1
        f, r = self.tapes[0][row.owner], self.tapes[1][col.owner]
        if not prechecked:
            self._open(0, f)
            if f.has(col, self.s):
                return True
            if f.done:
                return False
            self._open(1, r)
            if r.has(row, self.s):
                return True
            if r.done:
                return False
            if self.meeting:
                a, b = (f, r) if len(f.seen) <= len(r.seen) else (r, f)
                if any(self._member(v, b) for v in a.seen):
                    self.s["meetings"] += 1
                    return True
        while True:
            x = self._advance(0, f, row, col)
            y = self._advance(1, r, row, col)
            if f.has(col, self.s) or r.has(row, self.s):
                return True
            if f.done or r.done:
                return False
            if self._member(x, r) or self._member(y, f):
                self.s["meetings"] += 1
                return True

    def finish(self):
        self.s["count"] = checked(self.total)
        return self.s


class Control(Search):
    def _fold(self, row, col):
        remaining = len(self.p.b.slots)-col.rank
        if remaining <= 1:
            return False
        self.s["fold_checks"] += 1
        tape = self.tapes[0][row.owner]
        c = capacity(len(tape.first))
        if not tape.done or remaining-1 <= c:
            return False
        self.s.update(fold_rows=1, fold_slots=remaining, fold_capacity=c)
        for t in tape.first:
            self.s["fold_hits"] += 1
            if t in self.p.b.by_owner:
                payer = self.p.payer(row.owner, t)
                if payer and payer[0] == row.rank and payer[1] >= col.rank:
                    self.total += self.p.due(row.owner, t)
                    self.s["fold_credited"] += 1
        return True

    def run(self):
        if not self.active:
            return self.finish()
        fold = self.combined and self.safe
        for row in self.p.a.slots:
            changed = fold and self.p.a.first[row.owner] != row.literal
            for col in self.p.b.slots:
                if changed:
                    if self._fold(row, col):
                        break
                    changed = False
                self.s["identity_probes"] += int(self.p.star)
                if self.p.star and row.literal == col.literal:
                    self.s["identities"] += 1
                    continue
                # Use the two local first terms, independent of the candidate payer lookup.
                x, y = self.p.a.first[row.owner], self.p.b.first[col.owner]
                pays = (row.literal, col.literal) == (x, y) or self.p.star and x == y
                self.s["cells"] += int(pays)
                due = self.p.due(row.owner, col.owner) if pays else 0
                self.s["zero_due"] += int(due == 0)
                before = len(self.log)
                if self.claim(row, col):
                    self.total += due
                changed = fold and before != len(self.log)
                self.s["reused"] += int(before == len(self.log))
        return self.finish()
