"""Verify prices on unrestricted histories by a forward scan of each physical column."""

from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class Charge:
    requested: int
    block: int
    # Hits, triangle charge, fifth-vertex charge, bridge missing.
    options: tuple


def layout(trace, k, rows, joins):
    n = len(rows)
    r = (k - 2) // 2
    assert len(joins) == n - 1 and all(type(x) is int for x in joins)
    assert joins == sorted(set(joins))
    lower = -1
    for row, upper in zip(rows, joins + [len(trace.batches) - 1], strict=True):
        assert set(row) == {"early", "fillers", "choices", "gaps", "rhs"}
        gaps = row["gaps"]
        assert len(gaps) == 4 and all(type(t) is int for t in gaps)
        assert lower < min(gaps) and max(gaps) < upper and gaps == sorted(set(gaps))
        assert row["rhs"] == [1 + r, 2 + 3 * r, 1 + 2 * r]
        assert all(type(x) is int for x in row["rhs"])
        assert len(row["fillers"]) == r and len(row["choices"]) == 6
        lower = upper
    shared = {f"F{i}" for i in range(r)}
    local = {name + str(i): i for i in range(n) for name in "ZXYPVU"}
    assert trace.width == len(shared) + len(local)
    for c, _, t in trace.requests:
        assert c in shared or (c in local and local[c] == bisect_left(joins, t))
    assert trace.connected()

    bridges = set()
    for j, t in enumerate(joins):
        edges = [e for e, (a, b) in trace.stays.items() if a <= t < b]
        assert len(edges) == 2 * r
        assert {trace.requests[e][:2] for e in edges} == {
            (c, b) for c in shared for b in (1, 2)
        }
        for e in edges:
            start, end = trace.stays[e]
            assert rows[j]["gaps"][-1] < start <= t < end <= rows[j + 1]["gaps"][0]
        bridges.update(edges)
    return bridges, shared


def prices(trace, k, rows, joins, bridges):
    """Recompute every table, its tight offset and the rounded bound."""
    groups = {e: g for g in trace.visits for e, _ in g.incoming}
    targets = {}
    for j, row in enumerate(rows):
        ids = [row["early"]] + row["fillers"] + row["choices"]
        assert all(type(e) is int and e in groups for e in ids)
        for e in ids:
            g = groups[e]
            assert g not in targets
            end = trace.stays[e][1]
            assert bisect_left(joins, end) == j
            early = 2 * int(e == row["early"])
            pad = 2 * int(e in row["fillers"])
            targets[g] = (early, pad, *(pad + int(e == c) for c in row["choices"]))

    totals = [[2 * k, 5 * k] + [3 * k] * 6 for _ in rows]
    columns = defaultdict(list)
    for g in trace.visits:
        if not g.incoming:
            continue
        end = trace.stays[g.incoming[0][0]][1]
        j = bisect_left(joins, end)
        shifts = targets.get(g, (0,) * 8)
        offsets = [0] * 8
        options = []
        crossing = {e for e, _ in g.incoming if e in bridges}
        for hits, selected in g.options():
            first, third, u, v = (
                sum(trace.spans(e, t) for e in selected) for t in rows[j]["gaps"]
            )
            weights = (2 * first, 2 * u + 3 * v, *([2 * u + v] * 6))
            table = [(w + s) // 4 for w, s in zip(weights, shifts, strict=True)]
            for i, (w, f) in enumerate(zip(weights, table, strict=True)):
                offsets[i] = max(offsets[i], 4 * f - w)
            # This roster also admits exactly this table at (2/3,2/3).
            assert table[1] == (2 * (u + v) + shifts[1] // 2) // 3
            common = 14 * (first + 2 * third + table[0])
            low = common + 4 * u + 9 * v + sum(table[2:])
            high = common + 14 * table[1]
            options.append((hits, low, high, not crossing.issubset(selected)))
        if crossing:
            assert len(crossing) == 2 and g.requested == 3
            assert all(low == high == 0 for _, low, high, _ in options)
        if len(options) == 4:
            # Each paired hit already supplies one unit of discount.
            for side in (1, 2):
                a, b, c, d = (option[side] for option in options)
                assert a + d - b - c <= 14
        assert tuple(offsets) == shifts
        for i, theta in enumerate(offsets):
            totals[j][i] += theta
        columns[g.column].append(Charge(g.requested, j, tuple(options)))

    rights = []
    for numerator, row in zip(totals, rows, strict=True):
        h, upper, *triangle = [z // 4 for z in numerator]
        assert [h, upper, *triangle] == row["rhs"][:2] + [row["rhs"][2]] * 6
        assert upper == (4 * k + len(row["fillers"])) // 3
        common = 14 * (3 * k + h)
        rights.append((common + 13 * k + sum(triangle), common + 14 * upper))
    return columns, rights


def maximize(column, chosen):
    # The low two state bits tell which previous requests were hits.
    # The third bit tracks any missing carry across a copy boundary.
    states = {0: 0}
    for visit in column:
        after = {}
        use = (chosen >> visit.block) & 1
        for hits, low, high, missing in visit.options:
            base = 14 * int(hits == visit.requested) - (high if use else low)
            for state, value in states.items():
                tail = (state & ~visit.requested) | hits | (4 * missing)
                score = value + base + 14 * (state & hits).bit_count()
                if tail not in after or score > after[tail]:
                    after[tail] = score
        states = after
    best = max(states.values())
    lost = [best - score for state, score in states.items() if state & 4]
    return best, min(lost, default=None)


def check_all(trace, k, rows, joins, bridges, cold, optimum):
    columns, rights = prices(trace, k, rows, joins, bridges)
    n = len(rows)
    # Split at unpriced, full-column bridges. Resetting the state omits
    # their bonuses and two adjacent continuations, at most five per link.
    independent = [list(pair) for pair in rights]
    for column in columns.values():
        local = defaultdict(list)
        for visit in column:
            if not any(missing for _, _, _, missing in visit.options):
                local[visit.block].append(visit)
        for j, segment in local.items():
            for choice in (0, 1):
                independent[j][choice] += maximize(segment, choice << j)[0]
    assert all(low == high + 4 for low, high in independent)
    weighted = sum(high for _, high in independent) + 70 * (len(bridges) // 2)
    assert 14 * cold - weighted == 14 * optimum
    frontier = [7 * optimum - 2 * (n - s) for s in range(n + 1)]

    # An independent unsplit calculation for every subset in the packet.
    # The preceding certificate works for any n without subset enumeration.
    if n > 4:
        return frontier
    for mask in range(1 << n):
        gain = sum(pair[(mask >> i) & 1] for i, pair in enumerate(rights))
        losses = []
        for column in columns.values():
            best, loss = maximize(column, mask)
            gain += best
            if loss is not None:
                losses.append(loss)
        lower14 = 14 * cold - gain
        assert lower14 == 2 * frontier[mask.bit_count()]
        if mask == (1 << n) - 1:
            assert min(losses) == 42
    return frontier
