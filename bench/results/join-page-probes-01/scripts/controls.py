"""Bind the finite lower-bound requests to both page readers and check high probe budgets."""

from collections import Counter
from hashlib import sha256
from itertools import accumulate, product
from json import dumps

from compact import Compact
from family import Domain, Index, Read, page_b
from selfjoin import Self, SelfIndex
from selfjoin import page as self_page


def finite_certificate():
    """Read the 315 complete pages whose terms reveal the block sums."""
    n, h, length = 4096, 64, 127
    x = tuple(int((j * 104729 + 13) % 10007 % 7 < 3) for j in range(n))
    attested = Compact.encode(x, h)
    assert len(attested) == 80
    advice = Compact(n, h, attested)
    sizes = [13] * 314 + [14]
    assert sum(sizes) == n
    plans = {}
    for label, domain, constructor, reader, shift in (
        ("B", Domain, Index, page_b, 0),
        ("self", Self, SelfIndex, self_page, 1),
    ):
        d = domain(n)
        index = constructor(d, x)
        markers = index.postings[d.marker] if shift else index.inner[d.b, d.marker]
        position = {subject: j for j, subject in enumerate(markers)}
        assert len(position) == 4 * n
        modes = {}
        for mode in ("slot", "posting"):
            counts = Counter()
            peak = inferred = start = 0
            for a in accumulate(sizes):
                request = (a - 1) * (d.M + shift) + shift + n
                read = Read(index, mode)
                advice.words = 0
                rows = reader(d, request, length, advice, read)
                # This uses only the first returned subject and public marker list.
                new_count = n - position[rows[0][2]]
                assert new_count - inferred == sum(x[start:a])
                assert len(rows) == length
                assert all(
                    row == (2 * a - 1, d.marker, markers[n - new_count + j])
                    for j, row in enumerate(rows)
                )
                inferred, start = new_count, a
                counts["pages"] += 1
                counts["tuples"] += length
                counts["probes"] += read.count
                counts["advice_fields"] += advice.words
                peak = max(peak, read.count)
            assert inferred == sum(x) and peak == 32 and counts["pages"] == 315
            modes[mode] = dict(counts, max_probes=peak)
        plans[label] = modes
    return dict(
        n=n,
        length=length,
        payload_bytes=len(attested),
        payload_sha256=sha256(attested).hexdigest(),
        plans=plans,
    )


class EndSums:
    """A pair decoder with two short summary counts, used when n/2<=d<=n."""

    def __init__(self, x, d):
        n = len(x)
        assert n <= 2 * d <= 2 * n
        self.n, self.d = n, d
        u = n - d
        self.width = u.bit_length()
        self.bits = sum(x[:u]) | (sum(x[d:]) << self.width)
        assert self.bits.bit_length() <= 2 * self.width

    def pair(self, i, read):
        u = self.n - self.d
        if i < self.n:
            # Read through the needed bit, from the beginning or after the
            # disclosed prefix. Leave the final read outside the prefix sum.
            start = u if i >= u else 0
            prefix = self.bits & ((1 << self.width) - 1) if start else 0
            return prefix + sum(read(j) for j in range(start, i)), read(i)
        k = i - self.n
        stop = self.d if k < self.d else self.n
        suffix = self.bits >> self.width if stop == self.d else 0
        bit = read(k)
        suffix += bit + sum(read(j) for j in range(k + 1, stop))
        return k + suffix, 1 - bit


class Trace(Read):
    def __init__(self, index):
        super().__init__(index, "posting")
        self.visited = []

    def __call__(self, j):
        self.visited.append(j)
        return super().__call__(j)


def check_high_cost():
    totals = Counter()
    for n in range(1, 5):
        for x in product((0, 1), repeat=n):
            for name, domain, constructor, reader in (
                ("B", Domain, Index, page_b),
                ("self", Self, SelfIndex, self_page),
            ):
                d = domain(n)
                index = constructor(d, x)
                expected = index.expand() if name == "self" else index.expand(d.b)
                for limit in range((n + 1) // 2, n + 1):
                    advice = EndSums(x, limit)
                    read = Trace(index)
                    visited = read.visited
                    for length in range(1, n + 1):
                        for r in range(len(expected) - length + 1):
                            visited.clear()
                            got = reader(d, r, length, advice, read)
                            assert got == expected[r : r + length]
                            assert len(visited) <= limit
                            if visited:
                                assert visited == list(
                                    range(visited[0], visited[0] + len(visited))
                                )
                            totals[name + "_pages"] += 1
                            totals[name + "_probes"] += len(visited)
    return totals


def check_c_frequencies():
    checks = 0
    for n in range(1, 65):
        for length in range(1, n + 1):
            # The two appearances of a signal are n positions apart.
            delta = [0] * (2 * n + 1)
            for start in range(2 * n - length + 1):
                delta[start] += 1
                delta[start + length] -= 1
            uses = list(accumulate(delta))
            for i in range(1, n + 1):
                count = uses[i - 1] + uses[n + i - 1]
                assert count == length + min(i, n - i + 1, length, n - length + 1)
                checks += 1
    return checks


if __name__ == "__main__":
    assert __debug__
    print(
        dumps(
            dict(
                batch=finite_certificate(),
                high_cost=check_high_cost(),
                frequency_tests=check_c_frequencies(),
            ),
            indent=2,
            sort_keys=True,
        )
    )
