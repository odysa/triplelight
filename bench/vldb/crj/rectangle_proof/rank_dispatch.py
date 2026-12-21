"""Independent full-grid audit of positive native rank controls on 64-bit targets."""
from collections import Counter, defaultdict

from .activation_dispatch import _Observed, _Pointers
from .fold import Masks, PLANS
from .probe_traces import _Replay
from .slots import POLICIES, Remap


MASKED = PLANS + ("switch",)
PACKED = MASKED + POLICIES


def _capacity(records, minimum=4):
    return max(minimum, 1 << (records - 1).bit_length()) if records else 0


def directory_bytes(n, labels, postings, layers):
    return (24 * _capacity(labels) + 4 * _capacity((4 * labels + 2) // 3, 8)
            + 8 * _capacity(postings) + 48 * _capacity(layers) + 12 * n * layers)


def _index(m, n, groups, policy):
    charge = 1024 + 16 * m + 8 * groups + 36 * n
    if policy in PACKED:
        charge += 256
    if policy == "double":
        return charge + 36 * n
    trees = 2 if policy == "runs" else 1
    return charge + 8 * n + 8 * trees * _capacity(n, 1) + (16 * n if trees == 2 else 0)


class _Roster:
    """Fully expanded membership sets. Scan contiguous jumps instead of querying trees."""

    def __init__(self, policy, columns, arrivals, m, *, memo_stop=None, rank_stop=None,
                 slot_width=31, slot_deny=False, election=None, renewal=None,
                 mode="any", seed=None, audit=None, retired=()):
        self.policy = policy
        if mode not in ("any", "paid", "full") or (mode != "any" and policy != "switch"):
            raise ValueError("unknown nomination mode")
        self._mode = mode
        self._audit = audit
        self._unowned = set(columns) if mode == "full" else set()
        self._observer = election if renewal is None else renewal
        self._renewal = renewal
        if election is not None and policy != "reset":
            raise ValueError("experimental elections require an unmodified roster")
        if renewal is not None and (policy != "deficit" or slot_deny or rank_stop):
            raise ValueError("renewal assumes a fully funded deficit experiment")
        self._columns = columns
        self._n = len(columns)
        self.gone = set(retired)
        self._population = self._n + len(self.gone)
        self._after = {next(iter(arrivals.right[t])): i + 1 for i, t in enumerate(columns)}
        self._owners = {}
        self._promoted = {}
        self._support = defaultdict(set)
        self._dense = {}
        self._reverse = arrivals.right
        self._postings = 0
        self._pointers = defaultdict(_Pointers)
        self._mask = None
        self._released = self._limited = False
        self._rank_stop = rank_stop
        self._exposures = 0
        if policy in PACKED:
            if renewal is not None:
                self._mask = renewal
            elif policy in POLICIES:
                labels = (next(iter(row)) for row in arrivals.left.values() if row)
                self._mask = Remap(self._n, policy, width=slot_width, deny=slot_deny,
                                   labels=labels, election=election)
            else:
                plan = "fold" if policy == "switch" else policy
                self._mask = Masks(self._n, plan, stop_after=memo_stop)
            self._pos = {t: j for j, t in enumerate(columns)}
        self.fields = Counter(contact_group_skips=0, contact_direct_skips=0, contact_paid=0,
                              contact_local_hops=0, contact_ordinal_checks=0,
                              contact_index_bytes=_index(m, self._n, len(self._after), policy))
        if policy != "double":
            for field in ("assignments", "cached_new", "conflicts", "order", "jumps",
                          "alternations", "full", "locks", "dense_jumps"):
                self.fields["rank_" + field] = 0
            if seed is not None:
                self._promoted.update(seed.ranks)
                self._support.update({v: set() for v in seed.ranks})
                self._owners.update(seed.owners)
                self._unowned.difference_update(self._owners)
                for t, rank in self._owners.items():
                    self._mask.change(self._pos[t], rank)
                self.fields["rank_assignments"] = len(seed.owners)
            # Keep retired hits for the original universal and dense
            # thresholds, without listing them for future assignment.
            for t in sorted(self.gone):
                for v in arrivals.right[t]:
                    if self._expose():
                        self._support[v].add(t)
            if self.gone:
                for v, support in self._support.items():
                    if 2 * len(support) >= self._population:
                        # A retired-only label can still occupy the
                        # first lock and block later dense witnesses.
                        self._dense[v] = set()
            for t in columns:
                for v in arrivals.right[t]:
                    self._hit(t, v)

    def retire(self, t):
        self.gone.add(t)
        self._unowned.discard(t)
        if self._mask:
            self._mask.change(self._pos[t], None)

    def _assign(self, t, v):
        self._owners[t] = self._promoted[v]
        self._unowned.discard(t)
        self.fields["rank_assignments"] += 1
        if self._mask:
            self._mask.change(self._pos[t], self._promoted[v])

    def _encoded(self, rank):
        if self.policy in POLICIES:
            return self._mask.code(rank) is not None
        return rank <= 31

    def _expose(self):
        if self._limited:
            return False
        self._exposures += 1
        if self._exposures == self._rank_stop:
            self.fields["rank_limited_at"] = self._exposures
            self._limited = True
            return False
        return True

    def _hit(self, t, v):
        if self._mask:
            self._mask.mark(self._pos[t], v)
        if not self._expose():
            return
        if t not in self._owners:
            if v in self._promoted:
                self._assign(t, v)
                if self.policy in POLICIES:
                    self._mask.flush(self._promoted[v])
            else:
                self._postings += 1
        self._support[v].add(t)
        if v in self._dense:
            self._dense[v].add(t)
        elif (self.policy in ("dense", "runs", "bits", *PACKED) and self._population > 1
              and 2 * len(self._support[v]) >= self._population):
            # A layer sees retained evidence in *all* columns at birth.
            # If priming later stalls, it can contain more than the
            # directory count used for the universal test.
            self._dense[v] = {u for u in self._columns if v in self._reverse[u]}

    def _cover(self, v):
        if self.policy in ("prefix", "double") or self._full or self._released:
            return
        if len(self._support.get(v, ())) == self._population:
            self.fields["rank_full"] += 1
            self._full = True
        elif self._lock is None and v in self._dense:
            self._lock = v
            self.fields["rank_locks"] += 1

    def start(self, row):
        if self._renewal is not None:
            self._renewal.start(next(iter(row)))
        self._full = False
        self._pending = None
        self._lock = None
        self._after_rank = None
        self._until = 0
        self._row = row
        for v in row:
            self._cover(v)

    def _layer(self):
        if self.policy != "double":
            return ()
        return tuple(v for v in self._promoted if v in self._row)

    def _jump(self, s, j, t):
        if self.policy == "double" or self._released:
            return False
        if self._after_rank is not None and j != self._after_rank:
            self.fields["rank_alternations"] += 1
        self._after_rank = None
        present = {rank for v, rank in self._promoted.items() if v in self._row}
        rank = self._owners.get(t)
        if self.policy not in ("bits", "runs", *PACKED):
            end = 1
            while end in present:
                end += 1
            present = set(range(1, end))
        if rank in present:
            if self._observer is not None:
                self._observer.missed(s, rank)
            if self.policy in ("bits", *PACKED):
                present = {k for k in present if self._encoded(k)}
            elif self.policy == "runs":
                lo = hi = rank
                while lo - 1 in present:
                    lo -= 1
                while hi + 1 in present:
                    hi += 1
                present = set(range(lo, hi + 1))
            self.fields["rank_jumps"] += 1
            self._until = j + 1
            while self._until < self._n:
                candidate = self._columns[self._until]
                passive = self.policy in POLICIES and self._mask.passive(self._until)
                if not passive and candidate not in self.gone and self._owners.get(candidate) not in present:
                    break
                self._until += 1
            self._after_rank = self._until
            return True
        if t not in self._unowned and (self._full or self._lock is not None and t in self._dense[self._lock]):
            self.fields["rank_dense_jumps"] += 1
            self._until = j + 1
            while self._until < self._n:
                u = self._columns[self._until]
                if u in self._unowned or not self._full and u not in self._dense[self._lock]:
                    break
                self._until += 1
            return True
        return False

    def visit(self, s, f, j, t, values):
        if j < self._until or self._full and not self._unowned:
            return False
        memo = self._mask and (self.policy != "switch" or self.fields["rank_alternations"] > 0)
        if memo and not self._released:
            if self._pending is None:
                ranks = {r for v, r in self._promoted.items() if v in self._row and self._encoded(r)}
                self._pending = self._mask.successor(j, f, ranks)
                for k in range(j, self._n):
                    column = self._columns[k]
                    if self._renewal is not None and self._renewal.passive(k):
                        if (column not in self.gone and f not in self._reverse[column]
                                and column != f and s not in self._reverse[column]):
                            raise ArithmeticError("unsupported permanent local deletion")
                        continue
                    if (column not in self.gone and f not in self._reverse[column]
                            and self._owners.get(column) not in ranks):
                        if k != self._pending:
                            raise ArithmeticError("masked successor missed a visible column")
                        break
                else:
                    if self._pending != self._n:
                        raise ArithmeticError("masked successor returned a hidden column")
            if j != self._pending:
                return False
            self._pending = None
            if t in self.gone or f in values:
                raise ArithmeticError("masked successor returned a blocked column")
        if t in self.gone:
            return False
        mask = self._layer()
        if any(v in values for v in mask):
            return False
        layer = self._pointers[mask]
        if f in values:
            self.fields["contact_local_hops"] += 1
            self._until = layer.follow(j, values[f])
            return False
        layer.stop(j)
        self.fields["contact_ordinal_checks"] += 1
        if self._jump(s, j, t):
            return False
        label = next(iter(values))
        if label == s or label in self._row:
            self.fields["contact_group_skips"] += 1
            self._until = self._after[label]
        elif t in self._row or s in values:
            self.fields["contact_direct_skips"] += 1
        else:
            return True
        return False

    def release(self, calls, events):
        self._released = True
        self.fields.update(rank_released_calls=calls, rank_released_after=events)

    def observe(self, s, t, values, forward, reverse, paid, answer):
        row = self._row
        if paid:
            self.fields["contact_paid"] += 1
        if self._released:
            return
        if self.policy != "double":
            for v in reverse:
                self._hit(t, v)
                if v in row and not self._limited:
                    self._cover(v)
            for v in forward:
                self._cover(v)
        if self._limited:
            return
        if not answer or s in values or t in row or next(iter(values)) in row or next(iter(row)) in values:
            return
        common = row.keys() & values.keys()
        if self.policy == "double":
            if len(self._promoted) < 2 and self._promoted.keys().isdisjoint(common):
                v = next(v for v in row if v in common)
                self._promoted[v] = len(self._promoted) + 1
        elif t in self._owners:
            if not paid:
                reached = any(r == self._owners[t] and v in row for v, r in self._promoted.items())
                self.fields["rank_order" if reached else "rank_conflicts"] += 1
        elif paid or self._mode != "paid":
            v = min(common)
            if v in self._promoted:
                raise ArithmeticError("duplicate promotion")
            self._promoted[v] = len(self._promoted) + 1
            self.fields["rank_cached_new"] += not paid
            for u in self._support[v]:
                if u not in self._owners and u not in self.gone:
                    self._assign(u, v)
            if self.policy in POLICIES:
                self._mask.flush(self._promoted[v])

    def finish(self):
        for layer in self._pointers.values():
            layer.stop(self._n)
        if self._audit is not None:
            active = {t: rank for t, rank in self._owners.items() if t not in self.gone}
            self._audit(dict(self._promoted), active)

    def summarize(self):
        if self._mask:
            self._mask.validate()
            counters = self._mask.counters()
            if counters["queries"]:
                for name, value in counters.items():
                    self.fields["mask_" + name] = value
            if self._mask.stopped_at is not None:
                self.fields["mask_limited_at"] = self._mask.stopped_at
            if self.policy in POLICIES:
                for name, value in self._mask.slots().items():
                    self.fields[name] = value
        self.fields["contact_jump_bytes"] = sum(p.charge() for p in self._pointers.values())
        self.fields["contact_promotions"] = len(self._promoted)
        if self.policy != "double":
            labels, layers = len(self._support), len(self._dense)
            charged = directory_bytes(self._n, labels, self._postings, layers)
            self.fields.update(rank_labels=labels, rank_postings=self._postings, rank_layers=layers,
                               rank_bytes=charged)
            self.fields["rank_limited"] = self._limited or self._released
            self.fields["rank_released"] = self._released
        return self.fields


def replay(job, rows, columns, closure, policy, *, release=None, renewal=None, carried=None,
           refusal=None, release_at=None, **limits):
    seen = _Observed(job)
    buckets = {}
    for t in columns:
        if seen.right[t]:
            buckets.setdefault(next(iter(seen.right[t])), []).append(t)
    ordered = [t for bucket in buckets.values() for t in bucket]
    prepaid = Counter()
    if carried is not None:
        # Preserve original bucket order even if a retired column was
        # its group's earliest member. Whole-row replacements still
        # project onto *all* target IDs, including retired columns.
        expired, credits = carried
        ordered = [t for t in ordered if t not in expired]
        prepaid.update(credits)
    opened = [s for s in rows if seen.left.get(s)]
    if renewal is not None:
        if release is not None:
            raise ValueError("renewal assumes an uninterrupted rank directory")
        labels = [next(iter(seen.left[s])) for s in opened]
        renewal.install(opened, labels, ordered, limits.get("slot_width", 31))
    roster = _Roster(policy, ordered, seen, len(rows), renewal=renewal, **limits)
    fields = Counter(preclosed=0, closed_rows=0, closed_columns=0, forward_pairs=0,
                     future_pairs=0, replaced_pairs=0, negative_pairs=0)

    def pair(s, t):
        return (t, s) if job.row else (s, t)

    def done(key, side):
        return job._paths(key)[side].done(job._depths(key)[side])

    def retire(t, future):
        roster.retire(t)
        fields["closed_columns"] += 1
        for v in future:
            if v in seen.right[t]:
                fields["future_pairs"] += 1
                prepaid[v] += 1

    for t in ordered:
        if done(pair(rows[0], t), job.anchor):
            fields["preclosed"] += 1
            retire(t, opened)

    visits, decisions = [], []
    for i, s in enumerate(opened):
        row = seen.left[s]
        roster.start(row)
        f = next(iter(row))
        closed = False
        for j, t in enumerate(ordered):
            key = pair(s, t)
            values = seen.right[t]
            expected = key[1] in closure[key[0]]
            if closed or not roster.visit(s, f, j, t, values):
                retained = s in values or t in row or not row.keys().isdisjoint(values)
                if expected != retained or not retained and not (closed or t in roster.gone):
                    raise ArithmeticError("omitted a cell without retained evidence")
                continue
            a, b = len(row), len(values)
            start = len(job.events)
            decision = job.resolve(key)
            if decision[-1] != expected:
                raise ArithmeticError("explicit decision disagrees with closure")
            if len(visits) == release:
                instant = start if release_at is None else release_at
                if instant != start and (not start < instant < len(job.events)
                                         or job.events[instant][3] != "fr"[job.anchor]):
                    raise ArithmeticError("release is neither at entry nor before a paid round")
                roster.release(len(visits), instant)
            if refusal is not None and len(job.events) > refusal:
                if (not start < refusal or job.events[refusal - 1][0] != job.events[refusal][0]
                        or job.events[refusal - 1][3] != "fr"[job.anchor]):
                    raise ArithmeticError("expected refusal inside a paired round")
                # Reconstruct the unlimited paired round first. Refusal
                # leaves its demand visited but never advances the counters
                # charged only at a completed decision.
                job.rounds = job.events[refusal - 1][0]
                del job.events[refusal:]
                charges = roster.summarize()
                charges.update({"contact_" + k: v for k, v in fields.items()})
                return visits, decisions, charges
            seen.feed(job.events)
            paid = len(job.events) != start
            roster.observe(s, t, values, list(row)[a:] if paid else (), list(values)[b:] if paid else (),
                           paid, expected)
            visits.append(key)
            decisions.append(decision)
            if not expected:
                fields["negative_pairs"] += 1
            if done(key, job.anchor):
                retire(t, opened[i + 1:])
            if done(key, job.row):
                closed = True
                fields["closed_rows"] += 1
                fields["replaced_pairs"] += prepaid[s]
                fields["forward_pairs"] += sum(v in row for v in columns)
        roster.finish()
    charges = roster.summarize()
    charges.update({"contact_" + k: v for k, v in fields.items()})
    return visits, decisions, charges


def scan(graph, rows, columns, inverse, policy, **limits):
    job = _Replay(graph, inverse, False)
    for s, t in zip(rows, columns, strict=True):
        job.match((s, t))
    closure = graph.closure(rows, True, inverse)
    if any(not set(columns) <= closure[s] for s in rows):
        raise ValueError("expected a full positive grid")
    _, decisions, fields = replay(job, rows, columns, closure, policy, **limits)
    visits = [(s, t, value) for _, s, t, _, value in decisions]
    trace = [("fr".index(role), root, v, end) for _, _, _, role, root, _, v, end in job.events]
    return visits, trace, job.rounds, fields
