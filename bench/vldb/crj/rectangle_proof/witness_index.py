"""Ordered disjoint partner search over all currently live opposite arrival sets."""
from collections import Counter, OrderedDict
from itertools import islice

from .witness_cost import Clock
from .witness_heap import Heads


class Roster:
    """One head per role. Move it at most once during each fresh strip."""
    def __init__(self, n, width, stats, *, mode, direct, picker):
        if mode not in ("fixed", "eager", "lean", "memo", "defer", "sample", "off") or width:
            raise ValueError("invalid incidence plan")
        if direct not in ("none", "old", "fresh", "both", "seed"):
            raise ValueError("unknown direct index")
        self.seed = direct == "seed"
        if self.seed and mode == "off":
            raise ValueError("root exposure requires genuine old arrivals")
        self.mode = mode
        self.by_arrival = direct in ("fresh", "both", "seed")
        self.by_root = direct in ("old", "both")
        self.s, self.n = stats, n
        self.buckets = Heads(stats)
        self.out = {}
        self.head = [None]*n
        self.ordinal = [0]*n
        self.size = [0]*n
        self.live = bytearray(n)
        self.placed = bytearray(n)
        self.direct = {}
        self.clock = Clock(n, stats) if mode in ("defer", "sample") else None
        self.keys = [[] for _ in range(n)] if mode == "sample" else None
        self.picker = picker
        self.pending = []
        self.parked = []
        self.delay = Counter()
        self.blocker = {} if mode == "memo" else None
        stats["rank_slots"] += 3*n
        stats["rank_flags"] += 2*n

    def attach(self, axis, opposite):
        self.tapes = axis.tapes
        self.ranks = axis.index
        self.targets = opposite.index

    def _append_tail(self, vertex, j, position):
        if self.blocker is not None:
            self.s["guard_lookups"] += 1
            witness = self.blocker.get(vertex)
            if witness is not None:
                self.s["guard_memberships"] += 1
                if witness not in self.tapes[j].seen:
                    del self.blocker[vertex]
                    self.s["guard_invalidations"] += 1
        self.s["out_accesses"] += 1
        links = self.out.get(vertex)
        if links is None:
            links = self.out[vertex] = OrderedDict()
        links[j] = position
        self.s["tail_writes"] += 1

    def _arrive(self, j, vertex):
        if self.by_root:
            self.s["old_filter"] += 1
            if vertex in self.targets:
                self.direct.setdefault(vertex, []).append(j)
                self.s["old_appends"] += 1
        if self.mode == "off":
            return
        self.size[j] += 1
        self.s["registered"] += 1
        if self.keys is not None:
            self.keys[j].append(vertex)
            self.s["sample_entries"] += 1
        if self.head[j] is None:
            self.head[j], self.ordinal[j] = vertex, self.size[j]
            self.s["initial_heads"] += 1
        else:
            self._append_tail(vertex, j, self.size[j])

    def _add(self, j):
        self.buckets.insert(self.head[j], j)
        self.placed[j] = 1

    def _remove(self, j):
        self.buckets.erase(self.head[j], j)
        self.placed[j] = 0

    def change(self, rank, old, new):
        if old == new:
            return
        if old is None:
            self.live[rank] = 1
            self.s["activated_roles"] += 1
            if self.mode != "off" or self.by_root:
                for vertex in self.tapes[rank].seen:
                    self.s["activation_visits"] += 1
                    self._arrive(rank, vertex)
            self._add(rank)
        else:
            if self.placed[rank] or not self.live[rank]:
                raise ArithmeticError("only a detached rank can retire")
            self.live[rank] = 0

    def defer(self, rank, vertex):
        if self.placed[rank]:
            raise ArithmeticError("advancing an unclaimed partner")
        self.pending.append((rank, vertex))
        self.s["pending_writes"] += 1

    def _detach(self, rank, cause):
        self.s["detachment_tests"] += 1
        if rank is not None and self.placed[rank]:
            self._remove(rank)
            self.parked.append(rank)
            self.s[cause] += 1

    def open(self, fresh, star):
        if self.clock:
            self.clock.begin()
        if star:
            self.s["identity_probes"] += 1
            self._detach(self.ranks.get(fresh.key), "identity_skips")
        if self.by_root:
            self.s["old_lookups"] += 1
            for j in self.direct.pop(fresh.key, ()):
                self.s["old_scans"] += 1
                self._detach(j, "old_skips")
        if self.seed:
            self.seed_key = fresh.key
            self.s["seed_exposures"] += 1
            before = self.s["tail_scans"]
            self._common(fresh.key)
            self.s["seed_scans"] += self.s["tail_scans"]-before
        for vertex in fresh.seen:
            self.s["prefix_visits"] += 1
            self.expose(vertex)

    def start(self):
        # The ordinary scheduler starts a strip after supplying its existing tape.
        self.s["strips"] += 1

    def take(self, mask):
        j = self.buckets.top.first()
        if j is None:
            return self.n
        self._detach(j, "explicit")
        return j

    def _rotate(self, j, vertex, position):
        old = self.head[j]
        in_heap = self.placed[j]
        if in_heap:
            self._remove(j)
        self._append_tail(old, j, self.ordinal[j])
        self.head[j], self.ordinal[j] = vertex, position
        if in_heap:
            self._add(j)
            self.s["moving_in_heap"] += 1

    def expose(self, vertex):
        self.s["fresh_arrivals"] += 1
        if self.by_arrival:
            self.s["fresh_lookups"] += 1
            self._detach(self.ranks.get(vertex), "fresh_skips")
        if self.mode == "off":
            return
        if self.seed and vertex == self.seed_key:
            self.s["seed_duplicates"] += 1
            return
        self._common(vertex)

    def _common(self, vertex):
        self.buckets.hide(vertex)
        self.s["out_accesses"] += 1
        links = self.out.get(vertex, ())
        delayed = self.delay[vertex]
        scans = len(links)-delayed
        if scans < 0:
            raise ArithmeticError("inconsistent deferred tail")
        self.s["saved_rescans"] += delayed
        learn = False
        if self.blocker is not None and scans:
            self.s["guard_lookups"] += 1
            witness = self.blocker.get(vertex)
            if witness is not None:
                self.s["guard_memberships"] += 1
                if witness in self.buckets.hidden:
                    self.s["guard_hits"] += 1
                    self.s["guard_saved"] += scans
                    return
            learn = not delayed and scans > 1
        candidate = None
        self.s["tail_scans"] += scans
        for i in range(scans):
            j, position = links.popitem(last=False)
            self.s["tail_erases"] += 1
            head = self.head[j]
            if learn:
                if i == 0:
                    self.s["guard_memberships"] += 1
                    if head in self.buckets.hidden:
                        candidate = head
                elif candidate is not None and candidate != head:
                    self.s["guard_memberships"] += 1
                    if candidate not in self.tapes[j].seen:
                        candidate = None
            if self.clock:
                self.clock.scan(j, head, position)
            self.s["visibility_tests"] += 1
            if self.mode == "fixed" or head in self.buckets.hidden:
                links[j] = position
                self.s["tail_writes"] += 1
                if self.mode == "fixed":
                    self._detach(j, "fixed_skips")
            else:
                self._rotate(j, vertex, position)
                self.s["moves"] += 1
                if self.mode != "eager":
                    self.delay[head] += 1
                    self.s["delayed"] += 1
        if self.clock:
            self.clock.mark(vertex)
        if candidate is not None:
            self.blocker[vertex] = candidate
            self.s["guard_writes"] += 1

    def _reassign(self, j):
        k = self.picker(len(self.keys[j]))
        v = self.keys[j][k]
        self.s["draws"] += 1
        if v != self.head[j]:
            self.s["out_accesses"] += 1
            del self.out[v][j]
            self.s["tail_erases"] += 1
            self._rotate(j, v, k+1)
            self.s["resamples"] += 1

    def _retire(self, j):
        self.s["retired_roles"] += 1
        for vertex in islice(self.tapes[j].seen, self.size[j]):
            self.s["retirement_scans"] += 1
            if vertex != self.head[j]:
                self.s["out_accesses"] += 1
                del self.out[vertex][j]
                self.s["tail_erases"] += 1
        if self.keys is not None:
            self.keys[j].clear()

    def close(self):
        self.s["peak_parked"] = max(self.s["peak_parked"], len(self.parked))
        self.s["peak_pending"] = max(self.s["peak_pending"], len(self.pending))
        for j, v in self.pending:
            self.s["pending_reads"] += 1
            if self.live[j]:
                self._arrive(j, v)
        if self.clock:
            for j in self.clock.finish(self.size):
                if self.keys is not None and self.live[j]:
                    self._reassign(j)
        self.buckets.restore()
        for j in self.parked:
            if self.live[j]:
                self.s["restores"] += 1
                self._add(j)
            else:
                self._retire(j)
        self.pending.clear()
        self.parked.clear()
        self.delay.clear()
