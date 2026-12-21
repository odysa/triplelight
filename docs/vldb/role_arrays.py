"""Rebuild role masks from sorted SPO arrays and check every representative list.

Run python3 -B -m docs.vldb.role_arrays NAME=/path/to/rows.bin ...
Compare stdout to role-arrays.json. Only array digests and aggregates are published.
"""

from collections import Counter, defaultdict
import hashlib
from heapq import heappop, heappush
from itertools import groupby
import json
from pathlib import Path
import sqlite3
import struct
import sys
from tempfile import TemporaryDirectory


BIAS = 1 << 63
ROW = struct.Struct("<QQQ")
POLICIES = ("charge", "global", "predicate")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _rows(data):
    """SQLite integer order agrees with unsigned ID order after translation."""
    previous = None
    for row in ROW.iter_unpack(data):
        require(previous is None or previous < row, "need strictly increasing SPO input")
        previous = row
        yield tuple(x - BIAS for x in row)


def _scan(db, side):
    x, y = ("s", "o") if side == "forward" else ("o", "s")
    return db.execute(f"SELECT {x},p,{y} FROM g ORDER BY {x},p,{y}")


class Role:
    """The exact full fiber, including actual opposite IDs, is the grouping key."""

    def __init__(self, entries):
        self.aliases = {}
        self.groups = defaultdict(list)
        self.predicates = {}
        signatures = {}
        for x, group in groupby(entries, key=lambda row: row[0]):
            members = [(p, y) for _, p, y in group]
            signature = b"".join(struct.pack("<qq", p, y) for p, y in members)
            owner = signatures.setdefault(signature, x)
            if x == owner:
                self.predicates[x] = frozenset(p for p, _ in members)
            else:
                self.aliases[x] = owner
                self.groups[owner].append(x)
        self.rank = {x: i for i, x in enumerate(self.predicates)}

    def leader(self, x):
        owner = self.aliases.get(x, x)
        return owner if owner in self.predicates else None


class Plane:
    """One fixed bit per position in the corresponding terminal order."""

    def __init__(self):
        self.bits = bytearray()
        self.length = self.ones = 0

    def add(self, on):
        i, bit = divmod(self.length, 8)
        if bit == 0:
            self.bits.append(0)
        if on:
            self.bits[i] |= 1 << bit
            self.ones += 1
        self.length += 1

    def marked(self, first, count):
        """Decoding control. Skip empty machine words without requiring a select index."""
        n = first + count
        for i in range(first // 64, (n + 63) // 64):
            word = int.from_bytes(self.bits[8 * i:8 * (i + 1)], "little")
            word &= ((1 << min(n - 64 * i, 64)) - 1) ^ ((1 << max(first - 64 * i, 0)) - 1)
            while word:
                low = word & -word
                yield 64 * i + low.bit_length() - 1 - first
                word ^= low

    def record(self):
        n = self.length
        # Layout prices, excluding any header. Only the unpadded dense plane is built.
        low = (n // self.ones).bit_length() - 1 if self.ones else 0
        high = self.ones + ((n - 1) >> low) if self.ones else 0
        def sampled(bits):
            return 8 * ((bits + 63) // 64 + (bits + 511) // 512)

        return dict(bits=n, ones=self.ones, packed_bytes=len(self.bits),
                    word_and_sample_bytes=sampled(n), ef_low_width=low,
                    ef_word_and_sample_bytes=sampled(high) + 8 * ((self.ones * low + 63) // 64),
                    sha256=hashlib.sha256(self.bits).hexdigest())


class Terminal:
    """Alias blocks have the order of their representative, then their own IDs."""

    def __init__(self, tails, heads):
        self.heads = heads
        self.planes = {policy: Plane() for policy in POLICIES}
        self.starts = {}
        for owner, aliases in sorted(heads.groups.items()):
            first = self.planes["global"].length
            offsets = {}
            seen = {tails.leader(owner)}
            for term in aliases:
                role = tails.leader(term)
                self.planes["charge"].add(role not in seen)
                self.planes["global"].add(role is not None and role not in seen)
                seen.add(role)
            for p in sorted(heads.predicates[owner]):
                offsets[p] = self.planes["predicate"].length
                seen = {tails.leader(owner)}
                for term in aliases:
                    role = tails.leader(term)
                    live = role is not None and p in tails.predicates[role]
                    self.planes["predicate"].add(live and role not in seen)
                    seen.add(role)
            self.starts[owner] = first, offsets

    def _others(self, owner, p, policy):
        aliases = self.heads.groups[owner]
        first, offsets = self.starts[owner]
        start = offsets[p] if policy == "predicate" else first
        for rank in self.planes[policy].marked(start, len(aliases)):
            yield aliases[rank]

    def cells(self, leaders, p, policy):
        # A future leader is smaller than every member of its own unopened group.
        pending = []

        def advance(stream):
            x = next(stream, None)
            if x is not None:
                heappush(pending, (x, stream))

        for leader in leaders:
            while pending and pending[0][0] < leader:
                x, stream = heappop(pending)
                yield x
                advance(stream)
            yield leader
            if leader in self.starts:
                advance(self._others(leader, p, policy))
        while pending:
            x, stream = heappop(pending)
            yield x
            advance(stream)


def _direct(row, tails, heads, p):
    """Reference masks by first occurrences in the uncompressed ordered list."""
    leaders, seen, cells = [], set(), set()
    expected = {name: [] for name in POLICIES}
    marks = {name: [] for name in POLICIES}
    for x in row:
        role, goal = tails.leader(x), heads.leader(x)
        leader = x == goal
        if leader:
            leaders.append(x)
        active = role is not None
        live = {"charge": True, "global": active, "predicate": active and p in tails.predicates[role]}
        for name in POLICIES:
            if leader or (live[name] and (role, goal) not in cells):
                expected[name].append(x)
            if leader or (live[name] and role not in seen):
                marks[name].append(x)
        seen.add(role)
        cells.add((role, goal))
    return leaders, expected, marks


def check_direction(entries, tails, heads):
    terminal = Terminal(tails, heads)
    counts = Counter()
    cells, marks = Counter(), Counter()
    for (source, p), block in groupby(entries, key=lambda entry: entry[:2]):
        if source in tails.aliases:
            continue
        row = [entry[2] for entry in block]
        leaders, expected, target = _direct(row, tails, heads, p)
        require(sum(1 + len(heads.groups.get(x, ())) for x in leaders) == len(row),
                "a class is incomplete")
        counts["lists"] += 1
        counts["expanded"] += len(row)
        counts["quotient"] += len(leaders)
        if len(leaders) >= 8:
            ranks = [heads.rank[x] for x in leaders]
            counts["long_lists"] += 1
            counts["long_owners"] += len(ranks)
            counts["long_runs"] += 1 + sum(b != a + 1 for a, b in zip(ranks, ranks[1:]))
        for policy in POLICIES:
            actual = list(terminal.cells(leaders, p, policy))
            require(actual == expected[policy], "cell stream disagrees with original ID order")
            cells[policy] += len(actual)
            seen = set()
            selected = []
            for x in actual:
                role = tails.leader(x)
                if x not in heads.aliases or role not in seen:
                    selected.append(x)
                seen.add(role)
            require(selected == target[policy], "wrong ordered role marks")
            marks[policy] += len(selected)
    return dict(**counts, cells=dict(cells), marks=dict(marks),
                planes={name: plane.record() for name, plane in terminal.planes.items()})


def audit(data):
    with TemporaryDirectory() as directory:
        db = sqlite3.connect(str(Path(directory) / "rows.sqlite"))
        try:
            db.executescript("""
                PRAGMA temp_store=FILE;
                PRAGMA cache_size=-24000;
                CREATE TABLE g(s INTEGER,p INTEGER,o INTEGER, PRIMARY KEY(s,p,o)) WITHOUT ROWID;
            """)
            db.executemany("INSERT INTO g VALUES(?,?,?)", _rows(data))
            db.execute("CREATE INDEX opposite ON g(o,p,s)")
            s = Role(_scan(db, "forward"))
            o = Role(_scan(db, "reverse"))
            forward = check_direction(_scan(db, "forward"), s, o)
            reverse = check_direction(_scan(db, "reverse"), o, s)
            require(forward.get("quotient", 0) == reverse.get("quotient", 0), "asymmetric quotient")
            return dict(sha256=hashlib.sha256(data).hexdigest(), triples=len(data) // ROW.size,
                        forward=forward, reverse=reverse)
        finally:
            db.close()


def main(arguments):
    jobs = {}
    for item in arguments:
        name, path = item.split("=", 1)
        require(name and name not in jobs, "duplicate or empty graph name")
        jobs[name] = audit(Path(path).read_bytes())
    require(jobs, "supply NAME=/path/to/rows.bin")
    print(json.dumps({"format": "role-mask-study-v1", "graphs": jobs}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main(sys.argv[1:])
