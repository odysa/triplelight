"""Integer-only proof check for a synthetic 65-row subscription. Python 3.12."""

import hashlib
import json
import sys
from collections import Counter, defaultdict
from itertools import accumulate
from pathlib import Path


def construct(k, n):
    assert k >= 2 and k % 2 == 0 and n >= 1
    m = k // 2 - 1
    events, sizes, origins = [], [], []

    def bank():
        for j in range(m):
            events.extend([f"F{j}"] * 2)
            sizes.extend([65, 65])

    bank()
    for i in range(n):
        origins.append(len(sizes))
        events.extend(c if c == "D" else c + str(i) for c in "RRDYRPXPYYX")
        sizes.extend([65, 194, 195, 130, 131])
        bank()
    ids = {name: j for j, name in enumerate(dict.fromkeys(events))}
    roster = dict(
        project="synthetic",
        rows=65,
        width=len(ids),
        events=[ids[c] for c in events],
        sizes=sizes,
    )
    return roster, ids, origins


class Tape:
    def __init__(self, roster):
        width = self.width = roster["width"]
        events = roster["events"]
        assert roster["rows"] == 65 and set(events) == set(range(width))
        self.at, self.stops, self.words = {}, [], []
        self.next, self.prev, last = {}, {}, {}
        self.by_column = [defaultdict(list) for _ in range(width)]
        self.rows = []
        offset = 0
        for t, length in enumerate(roster["sizes"]):
            assert 1 <= length <= 512
            distinct = {}
            for p in range(offset, offset + length):
                event, row = divmod(p, 65)
                distinct[events[event] + width * (row // 64)] = None
            offset += length
            degree = Counter(word // width for word in distinct)
            assert 2 * max(degree.values()) <= width + 1
            self.rows.append([])
            for word in distinct:
                j = len(self.words)
                self.words.append(word)
                self.stops.append(t)
                self.rows[t].append(j)
                self.by_column[word % width][t].append(j)
                self.at[t, word] = j
                if word in last:
                    i = last[word]
                    self.next[i] = j
                    self.prev[j] = i
                last[word] = j
        assert offset == 65 * len(events)
        self.spans = [set() for _ in self.rows]
        for i, j in self.next.items():
            for t in range(self.stops[i], self.stops[j]):
                self.spans[t].add(i)

    def read(self, col, t, block=0):
        return self.at[t, col + self.width * block]

    def interval(self, col, t, u, block=0):
        i = self.read(col, t, block)
        assert self.next[i] == self.read(col, u, block)
        return i

    def simulate(self, keep):
        """Original tariff including full row offers, all reads before writes."""
        assert keep <= self.next.keys()
        active, load = set(), []
        paid = 0
        for t, batch in enumerate(self.rows):
            missed = [j for j in batch if self.words[j] not in active]

            def serve(mask):
                cols = Counter(
                    self.words[j] % self.width
                    for j in missed
                    if not mask & (1 << (self.words[j] // self.width))
                )
                return (self.width + 1) * mask.bit_count() + sum(
                    min(2 * count, 3) for count in cols.values()
                )

            paid += min(map(serve, range(4))) + sum(j in keep for j in missed)
            active.difference_update(self.words[j] for j in batch)
            active.update(self.words[j] for j in batch if j in keep)
            assert active == {self.words[i] for i in keep & self.spans[t]}
            load.append(len(active))
        assert not active
        return paid, load

    def connected(self):
        # Variables are stays. Edges join variables in a common capacity or
        # reward term after eliminating redundant scans and pricing writes.
        leader = {i: i for i in self.next}

        def find(i):
            while i != leader[i]:
                leader[i] = leader[leader[i]]
                i = leader[i]
            return i

        def link(indices):
            if indices:
                x, *others = indices
                for y in others:
                    leader[find(y)] = find(x)

        for span in self.spans:
            link(span)
        for i in self.prev.keys() & self.next.keys():
            link([self.prev[i], i])
        for column in self.by_column:
            for batch in column.values():
                link([self.prev[i] for i in batch if i in self.prev])
        assert len({find(i) for i in leader}) == 1


def charge(book, k, ids, origins):
    """Record linear and quadratic prices in quarter units."""
    m = k // 2 - 1
    base, lifted = Counter(), Counter()
    terms, extra = set(), set()
    witness = []
    for i, start in enumerate(origins):
        a, b, c, d, e = range(start, start + 5)
        for t, price in ((b, 6), (c, 2), (d, 1)):
            base.update({j: price for j in book.spans[t]})
        r, p, x, y = (ids[name + str(i)] for name in "RPXY")
        bridge = []
        if i + 1 < len(origins):
            end = origins[i + 1] + 1
            bridge = [(book.interval(ids["D"], b, end), book.interval(ids["D"], b, end, 1))]
        filler = []
        for j in range(m):
            f = ids[f"F{j}"]
            filler.append(
                (
                    book.interval(f, a - 2 * m + 2 * j + 1, e + 1 + 2 * j),
                    book.interval(f, a - 2 * m + 2 * j + 1, e + 1 + 2 * j, 1),
                )
            )
        across = {j for pair in filler for j in pair}
        assert len(across) == 2 * m and across <= book.spans[c] & book.spans[d]
        first = (book.interval(r, b, c), book.interval(r, b, c, 1))
        lone = book.interval(y, b, d)
        extra.add(lone)
        parity = [first] + bridge + filler
        assert {j for pair in parity for j in pair} | {lone} == book.spans[b]
        assert len(book.spans[b]) == 2 * len(parity) + 1
        local = [
            (book.interval(p, c, d), book.interval(p, c, d, 1)),
            (book.interval(x, c, e), book.interval(x, d, e, 1)),
            (book.interval(y, d, e), book.interval(y, c, e, 1)),
        ]
        # Each product consumes at least 4 units of the weighted cover.
        # The same holds per filler bit with one upper bound of 1.
        assert len({j for pair in local for j in pair} | across) == 6 + 2 * m
        for pair in local:
            assert sum(2 * (j in book.spans[c]) + (j in book.spans[d]) for j in pair) >= 4
        for j, h in parity + local:
            assert {book.words[j], book.words[h]} == {
                book.words[j] % book.width,
                book.words[j] % book.width + book.width,
            }
            assert book.stops[book.next[j]] == book.stops[book.next[h]]
            assert (j, h) not in terms and (h, j) not in terms
            terms.add((j, h))
        lifted.update({j: 4 for j in book.spans[b]})
        lifted[lone] += 4
        lifted.update({j: 4 for j in across})
        assert (k + 1) // 2 == 1 + m and (3 * k + len(across)) // 4 == 1 + 2 * m
        witness.append(
            dict(
                origin=a,
                capacity=b,
                single=lone,
                parity=parity,
                mixed=local,
                fillers=sorted(across),
            )
        )
    offset = 4 * len(origins) * (k + (1 + m) + (1 + 2 * m))
    return base, lifted, terms, offset, extra, witness


def minimize(book, names, base, lifted, terms, plans):
    """Every unconstrained history for each column, independently costed."""
    gross = gross_lifted = count = 0
    for column in names.values():
        batches = list(book.by_column[column].values())
        variables = [j for batch in batches for j in batch if j in book.next]
        members = set(variables)
        pairs = [(j, h) for j, h in terms if j in members]
        assert all(h in members for _, h in pairs)
        a, b, u, v = [members & plan for plan in plans]
        assert (a == u and b == v) or (a == v and b == u)

        def score(stays):
            hits = {book.next[j] for j in stays}
            rent = sum(min(3, 2 * sum(j not in hits for j in batch)) for batch in batches)
            raw = 4 * (rent + len(stays - hits))
            ordinary = raw + sum(base[j] for j in stays)
            repaired = raw + sum(lifted[j] for j in stays)
            repaired += 4 * sum(j in stays and h in stays for j, h in pairs)
            return ordinary, repaired

        lo = lo_strong = 10**9
        for mask in range(1 << len(variables)):
            current = {j for i, j in enumerate(variables) if mask & (1 << i)}
            ordinary, repaired = score(current)
            lo = min(lo, ordinary)
            lo_strong = min(lo_strong, repaired)
            count += 1
        assert score(a) == (lo, lo_strong)
        assert score(b)[0] == lo
        gross += lo
        gross_lifted += lo_strong
    return count, gross, gross_lifted


def plain_labels(book, ids, origins, k):
    """Explicit original service and start prices. The packed witness uses eighths."""
    # These short patterns are listed in quarters as (service, start).
    patterns = {
        "D": [(6, 0)] * len(origins),
        "R": [(6, 4), (4, 0), (6, 0)],
        "P": [(6, 4), (6, 0)],
        "X": [(8, 4), (7, 0)],
        "Y": [(8, 4), (8, 4), (5, 0)],
        "F": [(6, 4), (4, 0)] + [(5, 4), (4, 0)] * len(origins),
    }
    labels = bytearray(len(book.words))
    for name, col in ids.items():
        for block in (0, 1):
            pattern = patterns[name[0]]
            if block and name[0] in "XY":
                pattern = [(8, 4), (5 if name[0] == "X" else 7, 0)]
            positions = [
                j
                for group in book.by_column[col].values()
                for j in group
                if book.words[j] // book.width == block
            ]
            for j, (p, q) in zip(positions, pattern, strict=True):
                labels[j] = 2 * (9 * p + q)

    z = [0] * len(book.rows)
    for t in origins:
        z[t + 1 : t + 4] = [12, 4, 2]
    p = [x // 9 for x in labels]
    q = [x % 9 for x in labels]
    assert max(p) <= 16 and all(not x or i in book.next for i, x in enumerate(q))
    for batch in book.rows:
        rows, cols = Counter(), Counter()
        for j in batch:
            a, b = divmod(book.words[j], book.width)
            rows[a] += p[j]
            cols[b] += p[j]
        assert max(rows.values()) <= 8 * (1 + book.width) and max(cols.values()) <= 24
    pref = list(accumulate(z, initial=0))
    for i, j in book.next.items():
        assert p[j] + q[j] <= q[i] + pref[book.stops[j]] - pref[book.stops[i]]
    lower = sum(p) - k * sum(z)
    return lower, dict(labels=labels.hex(), cuts=[[t, w] for t, w in enumerate(z) if w])


def small_cache(book, k):
    """Search slot contents directly for the small cases. No prices or product rules."""
    states = {frozenset(): 0}
    for batch in book.rows:
        requests = {book.words[i] for i in batch}
        available = [book.words[i] for i in batch if i in book.next]
        step = {}
        for resident, previous in states.items():
            misses = requests - resident
            waiting = resident - requests
            columns = Counter(key % book.width for key in misses)
            paid = previous + sum(min(3, 2 * v) for v in columns.values())
            for mask in range(1 << len(available)):
                if len(waiting) + mask.bit_count() > k:
                    continue
                install = {w for j, w in enumerate(available) if mask & (1 << j)}
                new = waiting | install
                cost = paid + len(install & misses)
                step[new] = min(step.get(new, cost), cost)
        states = step
    assert len(states) == 1
    return states[frozenset()]


def verify(k, n):
    roster, ids, origins = construct(k, n)
    m = k // 2 - 1
    book = Tape(roster)
    book.connected()
    base, lifted, terms, offset, extra, rows = charge(book, k, ids, origins)
    names = list(ids)

    def choose(symbols):
        return {
            j
            for j in book.next
            if j not in extra and names[book.words[j] % book.width][0] in symbols
        }

    plans = [choose(c) for c in ("FRP", "FRXY", "FRPX", "FRY")]
    fresh, _ = book.simulate(set())
    costs, loads = zip(*(book.simulate(plan) for plan in plans))
    a, b, u, v = loads
    assert max(a) <= k and sum(costs[:2]) == sum(costs[2:])
    assert sum(q > k for q in b) == n
    for x, y, r, s in zip(a, b, u, v, strict=True):
        # Average feasible and both supports deviate from that average by
        # even integers. Some pair preserves marginals and fits this gap.
        assert x + y <= 2 * k and (x - y) % 4 == 0
        assert x + y == r + s and min(max(x, y), max(r, s)) <= k

    def mixed(row, stays):
        hits = sum(j in stays and h in stays for j, h in row["mixed"])
        return hits + len(set(row["fillers"]) & stays)

    for row in rows:
        assert all(a[row["capacity"] + t] + b[row["capacity"] + t] == 2 * k for t in range(3))
        assert row["single"] not in plans[0]
        assert sum(j in plans[0] and h in plans[0] for j, h in row["parity"]) == 1 + m
        assert mixed(row, plans[0]) == 1 + 2 * m
        assert mixed(row, plans[1]) == 2 + 2 * m
        assert sum(mixed(row, plan) for plan in plans[:2]) == 2 * (1 + 2 * m) + 1
    count, gross, repaired = minimize(book, ids, base, lifted, terms, plans)
    fractional4 = gross - 9 * n * k
    integer4 = repaired - offset
    assert fresh == 34 * n + 6 * m * (n + 1)
    assert fractional4 == 2 * (costs[0] + costs[1]) == 114 * n + 20 * m
    assert integer4 == 4 * costs[0] == 116 * n + 20 * m
    lower, root = plain_labels(book, ids, origins, k)
    assert lower == 2 * fractional4
    if k <= 4:
        assert small_cache(book, k) == costs[0]
    record = dict(
        k=k,
        cores=n,
        width=book.width,
        events=len(roster["events"]),
        occurrences=sum(roster["sizes"]),
        batches=len(book.rows),
        stays=len(book.next),
        histories=count,
        fresh=fresh,
        relaxed_quarters=fractional4,
        true=costs[0],
        rounded_gap=costs[0] - (fractional4 + 3) // 4,
        two_dirty_gap=2 * costs[0] - fractional4 // 2,
    )
    witness = dict(
        k=k,
        roster=roster,
        columns=ids,
        cuts=rows,
        root=root,
        starts={letter: sorted(plan) for letter, plan in zip("ABUV", plans, strict=True)},
        loads=dict(zip("ABUV", loads, strict=True)),
        costs=dict(zip("ABUV", costs, strict=True)),
    )
    return record, witness


def encode(row):
    return (json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def main(mode):
    if not __debug__:
        raise SystemExit("Use unoptimized Python")
    cases = [(2, 1), (2, 2), (2, 4), (4, 2), (8, 2), (64, 1), (64, 2)]
    records = []
    for k, n in cases:
        record, witness = verify(k, n)
        records.append(record)
    artifact = encode(witness)
    summary = dict(records=records, witness_sha256=hashlib.sha256(artifact).hexdigest())
    report = (json.dumps(summary, sort_keys=True, indent=2) + "\n").encode("ascii")
    for filename, data in (("witness64.json", artifact), ("results.json", report)):
        file = Path(__file__).resolve().with_name(filename)
        if mode == "--create":
            with file.open("xb") as sink:
                sink.write(data)
        else:
            assert file.read_bytes() == data
    print(
        "Verified",
        len(cases),
        "cases and",
        sum(r["histories"] for r in records),
        "local histories",
    )
    print("K=64, n=2", encode(records[-1]).decode(), end="")


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--create"]):
        raise SystemExit("check.py [--create]")
    main(sys.argv[1] if len(sys.argv) == 2 else None)
