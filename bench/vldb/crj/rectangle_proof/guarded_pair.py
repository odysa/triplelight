"""Combine two retained bridge labels while preserving a light mask's order."""
from .guarded_graph import checked
from .guarded_rebase import Rebase
from .guarded_retired import _empty


def _key(u, v):
    return (u, v) if u < v else (v, u)


class Guarded(Rebase):
    """Reserve one non-claim only for a true identity outside the live gaps."""
    def _begin(self, row, f):
        self.literal = row.literal
        return super()._begin(row, f)

    def _reserve(self, col):
        if not self.p.star:
            return 0
        self.s["guard_lookups"] += 1
        index = self.p.b.literal.get(self.literal)
        if index is None or index < col.rank:
            return 0
        self.s["guard_targets"] += 1
        slot = self.p.b.slots[index]
        tape = self.tapes[1][slot.owner]
        if _empty(tape):
            return 1
        self.s["guard_memberships"] += 1
        return int(self.label in tape.seen)


class Pairs(Guarded):
    """Cache at most one new certificate per activated row, with bounded holes."""
    def __init__(self, *args, limit=0, local=True, renew=True, last=False, **kwargs):
        super().__init__(*args, **kwargs)
        if limit not in (None, 0, 1, 2):
            raise ValueError("expected zero to two residual positions or no cache")
        self.limit, self.local, self.renew, self.last = limit, local, renew, last
        self.links = {}

    def _lookup(self, v):
        h = self.label
        if v == h:
            return
        self.s["pair_probes"] += 1
        if self.last:
            found = self.links.get(h)
            if found and found[0] == v:
                self.clip = found
        else:
            gaps = self.links.get(_key(h, v))
            if gaps is not None:
                self.clip = v, gaps

    def updated(self, side, tape, vertex, owner, fresh):
        super().updated(side, tape, vertex, owner, fresh)
        if (fresh and not side and self.support and self.stop and self.links
                and self.renew and self.clip is None):
            self._lookup(vertex)
            self.s["pair_late"] += int(self.clip is not None)

    def _entry(self, f):
        self.partner = self.clip = None
        self.inspected = False
        if self.links:
            for v in f.seen:
                self.s["pair_rows"] += 1
                self._lookup(v)
                if self.clip is not None:
                    self.s["pair_early"] += 1
                    return

    def _choose(self, f, t):
        if self.inspected or not t.seen or _empty(t):
            return
        self.inspected = True
        # Inspect at most one reverse set indirectly, after its ordinary claim.
        for v in f.seen:
            self.s["pair_choices"] += 1
            if v != self.label:
                self.s["pair_memberships"] += 1
                if v in t.seen:
                    self.s["pair_chosen"] += 1
                    self.partner = v
                    return

    def _held(self, rank, partner):
        slot = self.p.b.slots[rank]
        t = self.tapes[1][slot.owner]
        self.s["pair_targets"] += 1
        if _empty(t):
            return True
        self.s["pair_memberships"] += 1
        if self.label in t.seen:
            return True
        self.s["pair_memberships"] += 1
        return partner in t.seen

    def _cash(self, row, f, start):
        v, ranks = self.clip
        self.s["pair_clip"] += 1
        self.s["pair_ranks"] += len(ranks)
        for rank in ranks:
            if f.done:
                break
            if rank >= start and not self._held(rank, v):
                self.s["attempts"] += 1
                self._ordinary_cell(row, self.p.b.slots[rank])
        return [i for i in ranks if not self._held(i, v)]

    def _walk(self, row, f, mask, start):
        self._entry(f)
        if self.clip is not None:
            return self._cash(row, f, start)
        for rank in mask:
            if f.done:
                break
            if rank < start:
                continue
            if self.local and self.partner is not None and self._held(rank, self.partner):
                self.s["pair_local"] += 1
                continue
            self.s["attempts"] += 1
            slot = self.p.b.slots[rank]
            self._ordinary_cell(row, slot)
            if self.clip is not None:
                return self._cash(row, f, rank+1)
            self._choose(f, self.tapes[1][slot.owner])
        return mask

    def _record(self, gaps):
        h, v = self.label, self.partner
        key = h if self.last else _key(h, v)
        self.s["pair_certificates"] += 1
        self.s["pair_slots"] += len(gaps)
        self.s["pair_overwrites"] += int(key in self.links)
        self.links[key] = (v, tuple(gaps)) if self.last else tuple(gaps)
        self.s["pair_records"] = len(self.links)

    def _settle(self, row, f, mask, start):
        self.stop = True
        initial = mask.count
        ranks = self._walk(row, f, mask, start)
        self.s["closed_load" if f.done else "open_load"] += initial
        save = self.clip is None and self.partner is not None and self.limit is not None
        debit, gaps = 0, []
        for rank in ranks:
            if save and not self._held(rank, self.partner):
                if len(gaps) == self.limit:
                    self.s["pair_rejected"] += 1
                    save = False
                else:
                    gaps.append(rank)
            debit += self._charge(row, f, rank)
        if save:
            self._record(gaps)
        return checked(self._full(row)-debit)
