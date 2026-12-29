"""Canonical rectangles and independent physical scans of TLRECT01/02."""

from bisect import bisect_left
from dataclasses import dataclass
from hashlib import sha256
from heapq import merge
from itertools import chain
from struct import Struct

from columns import Invalid, Packed, Reader, WORD, COLUMN, require

SECTION = Struct("<QQQQ")
HEADER = Struct("<8sQQ")
ORDERS = ("SPO", "SOP", "PSO", "POS", "OSP", "OPS")


@dataclass(frozen=True, slots=True)
class Side:
    terms: Packed
    labels: Packed
    ends: Packed
    inverse: Packed

    @classmethod
    def read(cls, reader, rows, groups):
        return cls(reader.column(rows), reader.column(rows),
                   reader.column(groups), reader.column(rows))

    def ordinal(self, at):
        return self.inverse[at] if self.inverse.n else at

    def interval(self, label):
        return range(self.ends[label - 1] if label else 0, self.ends[label])

    def members(self, label):
        for row in self.interval(label):
            yield self.terms[self.ordinal(row)]

    def by_label(self):
        if self.inverse.n:
            for i in self.inverse.values():
                require(i < self.terms.n, "inverse outside membership array")
                yield self.terms[i], self.labels[i]
        else:
            yield from zip(self.terms.values(), self.labels.values(), strict=True)

    def check(self, groups, *, anchor, single, unique_lists):
        n = self.terms.n
        require(n == self.labels.n and groups <= n, "invalid number of memberships")
        require(self.ends.n == groups, "wrong number of label ends")
        before_term = before_label = -1
        needs_inverse = shared_terms = False
        for term, label in zip(self.terms.values(), self.labels.values(), strict=True):
            require(label < groups, "unknown label")
            require((term, label) > (before_term, before_label), "term order or duplicate")
            if anchor:
                require(term > before_term, "overlapping anchor groups")
            shared_terms |= term == before_term
            needs_inverse |= label < before_label
            before_term, before_label = term, label
        require(self.inverse.n == (n if needs_inverse else 0),
                "missing or superfluous inverse")
        first_previous = -1
        by_first_term = True
        begin = 0
        pairs = self.by_label()
        for label, end in enumerate(self.ends.values()):
            require(begin < end <= n, "empty group or invalid end")
            if single:
                require(end == begin + 1, "star must have one anchor")
            previous = -1
            for at in range(begin, end):
                term, selected = next(pairs)
                require(selected == label, "inverse assigned to wrong label")
                require(term > previous, "label order or duplicate inverse entry")
                if at == begin:
                    by_first_term &= term > first_previous
                    first_previous = term
                previous = term
            begin = end
        require(begin == n, "membership left out of label-major order")
        if unique_lists and shared_terms:
            self.check_equal_lists()
        return by_first_term

    def check_equal_lists(self):
        # Equal lists must share the same first member. Restrict the
        # directory to those labels starting at one term, then discard it.
        for _, run in self.term_runs():
            if len(run) == 1:
                continue
            signatures = {}
            for pos in run:
                label = self.labels[pos]
                span = self.interval(label)
                if self.ordinal(span.start) != pos:
                    continue
                digest = sha256()
                for term in self.members(label):
                    digest.update(WORD.pack(term))
                # A digest filters candidate equalities only. Exact comparison
                # is mandatory on every hit, even in the event of collisions.
                key = len(span), digest.digest()
                known = signatures.get(key)
                if known is None:
                    signatures[key] = label
                    continue
                bucket = [known] if isinstance(known, int) else known
                for old in bucket:
                    if all(x == y for x, y in zip(self.members(old),
                                                  self.members(label), strict=True)):
                        raise Invalid("equal neighborhoods split across grouped labels")
                bucket.append(label)
                signatures[key] = bucket

    def term_runs(self):
        previous = -1
        begin = 0
        for i, term in enumerate(self.terms.values()):
            if term != previous:
                if i:
                    yield previous, range(begin, i)
                previous, begin = term, i
        if self.terms.n:
            yield previous, range(begin, self.terms.n)

    def cover_neighbors(self, run, opposite):
        """Called for one (subject,predicate) prefix at a time."""
        if len(run) == 1 or len(run) == self.ends.n:
            yield from self.neighbors(run, opposite)
        elif not opposite.inverse.n:
            # Increasing labels already yield terms in increasing order.
            for pos in run:
                yield from opposite.members(self.labels[pos])
        elif len(run) <= 256:
            yield from self.neighbors(run, opposite)
        else:
            # A multi-label subject implies the objects partition the edges.
            # Sparse 1024-ordinal masks avoid scanning the entire object side.
            masks = {}
            for pos in run:
                for row in opposite.interval(self.labels[pos]):
                    block, bit = divmod(opposite.ordinal(row), 1024)
                    masks[block] = masks.get(block, 0) | (1 << bit)
            for block in sorted(masks):
                bits = masks[block]
                while bits:
                    low = bits & -bits
                    yield opposite.terms[block * 1024 + low.bit_length() - 1]
                    bits ^= low

    def neighbors(self, run, opposite):
        if len(run) == 1:
            yield from opposite.members(self.labels[run.start])
        elif len(run) == self.ends.n:
            # Multiple labels on this side imply the other is the partition.
            yield from opposite.terms.values()
        elif len(run) > 256:
            # Bound open merge cursors for a term with many memberships.
            for i in range(opposite.terms.n):
                label = opposite.labels[i]
                at = bisect_left(self.labels, label, run.start, run.stop)
                if at < run.stop and self.labels[at] == label:
                    yield opposite.terms[i]
        else:
            yield from merge(*(opposite.members(self.labels[i]) for i in run))


@dataclass(frozen=True, slots=True)
class Relation:
    predicate: int
    rows: int
    groups: int
    mode: int
    subjects: Side
    objects: Side
    by_first_term: bool

    @classmethod
    def read(cls, reader, previous, remaining):
        predicate, rows, groups, mode = reader.fields(SECTION)
        require(predicate > previous, "predicate order or duplicate")
        require(0 < groups <= rows <= remaining, "invalid section counts")
        require(mode < 4, "invalid mode")
        s = Side.read(reader, rows, groups)
        o = Side.read(reader, rows, groups)
        s_order = s.check(groups, anchor=mode < 2, single=mode == 0, unique_lists=mode == 2)
        o_order = o.check(groups, anchor=mode >= 2, single=mode == 3, unique_lists=mode == 1)
        area = a = b = 0
        for end_s, end_o in zip(s.ends.values(), o.ends.values(), strict=True):
            area += (end_s - a) * (end_o - b)
            a, b = end_s, end_o
        require(rows == area, "rectangle areas do not sum to the section count")
        return cls(predicate, rows, groups, mode, s, o, s_order if mode < 2 else o_order)

    def scan(self, order):
        first, second = self.subjects, self.objects
        if order.index("O") < order.index("S"):
            first, second = second, first
        p = self.predicate
        position = order.index("P")
        for a, run in first.term_runs():
            for b in first.neighbors(run, second):
                if position == 0:
                    yield p, a, b
                elif position == 1:
                    yield a, p, b
                else:
                    yield a, b, p


class Image:
    def __init__(self, data, source_rows):
        reader = Reader(data)
        magic, count, total = reader.fields(HEADER)
        require(magic in (b"TLRECT01", b"TLRECT02"), "bad magic")
        self.format = magic.decode("ascii")
        reader.version = 1 if magic == b"TLRECT01" else 2
        require(total == source_rows, "image and source row counts differ")
        require(count <= total, "too many predicates")
        previous = -1
        remaining = total
        self.relations = []
        for _ in range(count):
            relation = Relation.read(reader, previous, remaining)
            self.relations.append(relation)
            previous = relation.predicate
            remaining -= relation.rows
        require(remaining == 0, "section counts do not sum to header count")
        require(reader.offset == len(data), "trailing bytes")
        self.total = total
        self.bytes = len(data)
        self.columns = reader.ledger()

    def scan(self, order):
        require(order in ORDERS, "unknown physical order")
        flows = (r.scan(order) for r in self.relations)
        if order[0] == "P":
            yield from chain.from_iterable(flows)
        else:
            yield from merge(*flows)

    def ledger(self):
        modes = [0] * 4
        role_counts = {"subjects": 0, "objects": 0}
        stored = {"terms": 0, "labels": 0, "ends": 0, "inverse": 0}
        inverse = 0
        for r in self.relations:
            modes[r.mode] += 1
            for role in role_counts:
                side = getattr(r, role)
                role_counts[role] += side.terms.n
                inverse += side.inverse.n
                for name in stored:
                    col = getattr(side, name)
                    stored[name] += col.size
        sections = len(self.relations)
        headers = HEADER.size + sections * SECTION.size
        metadata = sections * 4 * COLUMN.size
        stored["headers"] = headers + 2 * metadata
        partitions = {
            "headers": headers,
            "incidence": stored["terms"] + stored["labels"] + metadata,
            "navigation": stored["ends"] + stored["inverse"] + metadata,
        }
        require(sum(stored.values()) == sum(partitions.values()) == self.bytes,
                "byte ledger mismatch")
        return {
            "rows": self.total, "predicates": sections, "mode_counts": modes,
            "groups": sum(r.groups for r in self.relations),
            "sections_numbered_by_first_anchor": sum(r.by_first_term for r in self.relations),
            "memberships": role_counts, "inverse_entries": inverse,
            "image_bytes": self.bytes, "section_bytes": stored, "role_bytes": partitions,
            **self.columns,
        }
