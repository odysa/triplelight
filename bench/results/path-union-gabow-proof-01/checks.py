"""Positive Warshall closure, the K policy, and offline checks of the G model."""

import itertools
import random
from bisect import bisect_left
from collections import Counter

from pathbits import (
    MAX_RANKS,
    PAGE,
    Meter,
    Stack,
    admit,
    bitmap_bytes,
    candidates,
    run,
    search_bytes,
)


def closure(arms):
    """Warshall on the full graph, with no reflexive initialization."""
    rows = {}
    order = []
    for arm in arms:
        for x in sorted(arm):
            if arm[x] and x not in rows:
                rows[x] = set()
                order.append(x)
            if arm[x]:
                rows[x].update(arm[x])
    for k in rows:
        for reachable in rows.values():
            if k in reachable:
                reachable.update(rows[k])
    output = tuple(x for x in order if x in rows[x])
    return tuple(sorted(output)), output


def sparse(arms):
    """Independent recursive lowlink implementation of the reference seek policy."""
    ids = candidates(arms)
    active, slot, positive, trace = [], {}, set(), []
    fresh = set(range(len(ids)))
    high = 0

    def following(x, root, start, skip):
        # Independent co-seek via an ordinary set.
        while start < len(ids):
            if skip and start > root and start not in fresh:
                start += 1
                continue
            key = ids[start]
            hits = []
            for steps, arm in enumerate(arms, 1):
                adj = arm.get(ids[x], ())
                pos = bisect_left(adj, key)
                if pos < len(adj):
                    hits.append(adj[pos])
                    if adj[pos] == key:
                        break
            y = min(hits, default=None)
            trace.append((ids[x], key, y, steps))
            if y is None:
                break
            start = bisect_left(ids, y)
            if start < len(ids) and ids[start] == y:
                return start
        return None

    def dfs(x, root):
        nonlocal high
        fresh.remove(x)
        low = slot[x] = len(active)
        active.append(x)
        high = max(high, len(active))
        start = root
        while True:
            y = following(x, root, start, low == 0)
            if y is None:
                break
            start = y + 1
            if y in fresh:
                child = dfs(y, root)
                if y in slot:
                    low = min(low, child)
            elif y == x:
                positive.add(ids[x])
            elif y in slot:
                low = min(low, slot[y])
        if low == slot[x]:
            cyclic = len(active) > low + 1
            while len(active) > low:
                y = active.pop()
                del slot[y]
                if cyclic:
                    positive.add(ids[y])
        return low

    for r in range(len(ids)):
        if r in fresh:
            dfs(r, r)
    assert not active and not slot
    return tuple(sorted(positive)), high, trace


def segments(trace, ranks):
    """Partition each subject's seeks at descents using only observed replies."""
    seen = set()
    rows = {}
    for x, _, y, count in trace:
        if x not in rows:
            rows[x] = (count, [None], [0])
            seen.add(x)
        _, children, counts = rows[x]
        counts[-1] += 1
        if y in ranks and y not in seen:
            children.append(ranks[y])
            counts.append(0)
            seen.add(y)
    assert seen == ranks.keys()
    return rows


def charge_bound(n, k, g, old):
    """Exact integer form of old/g <= k + nk ((k+1) - sqrt((k+1)^2 - 2))."""
    z = n * k * g
    lead = k * g + (k + 1) * z - old
    assert lead >= 0 and lead * lead >= ((k + 1) ** 2 - 2) * z * z


def charges(arms, trace, reference):
    ranks = {x: i for i, x in enumerate(candidates(arms))}
    n, k = len(ranks), len(arms)
    if not n:
        return
    g, old = segments(trace, ranks), segments(reference, ranks)
    e, children = 0, set()
    for x, (first, after, new) in g.items():
        _, parents, counts = old[x]
        assert after == parents
        extras = [a - b for a, b in zip(counts, new, strict=True)]
        assert min(extras) >= 0
        if any(extras):
            assert first == k
            rank = after[next(i for i, delta in enumerate(extras) if delta)]
            if rank is None:
                assert sum(extras) <= n - 1
                e += 1
            else:
                assert rank > 0 and rank not in children
                assert sum(extras) <= n - 1 - rank
                children.add(rank)
    t = len(children)
    m = e + t
    physical = sum(row[-1] for row in trace)
    assert len(trace) >= n + e and physical >= n + e + (k - 1) * m
    assert len(reference) - len(trace) <= m * (n - 1) - t * (t + 1) // 2
    charge_bound(n, 1, len(trace), len(reference))
    charge_bound(n, k, physical, sum(row[-1] for row in reference))


def check(arms):
    expected = closure(arms)
    meter = Meter()
    trace = []
    got = run(arms, meter=meter, trace=trace)
    assert got == expected, (arms, expected, got)
    old, high, reference = sparse(arms)
    assert old == expected[0] and meter.high == high
    assert meter.depth <= meter.high <= meter.depth + len(expected[0])
    assert meter.closed == len(candidates(arms)) and meter.bucket <= 64
    assert len(candidates(arms)) <= len(trace) <= len(reference) <= meter.closed**2
    # Same (subject, returned ID or exhaustion), in order. Each retained
    # seek starts at least as far along and uses no more arm probes.
    stream = iter(reference)
    for x, bound, y, calls in trace:
        for old_x, old_bound, old_y, old_calls in stream:
            if (x, y) == (old_x, old_y):
                assert old_bound <= bound and calls <= old_calls
                break
        else:
            raise AssertionError((arms, trace, reference))
    charges(arms, trace, reference)
    return len(trace), len(reference)


def graph(n, mask):
    return {
        i: tuple(j for j in range(n) if mask & (1 << (n * i + j))) for i in range(n)
    }


def exhaustive():
    totals = Counter()
    for n in range(5):
        for mask in range(1 << (n * n)):
            # Stubs keep all IDs in the candidate domain, even for isolated
            # vertices of the induced graph. Add gaps with no candidate rank.
            arm = {
                3 * i: tuple(sorted([3 * j for j in row] + [3 * i + 1]))
                for i, row in graph(n, mask).items()
            }
            arm[-1] = tuple(3 * i for i in range(n))
            new, old = check((arm,))
            totals["one"] += 1
            totals["strict"] += new < old
    for n in range(3):
        choices = [graph(n, mask) for mask in range(1 << (n * n))]
        for pair in itertools.product(choices, repeat=2):
            check(pair)
            totals["two"] += 1
    assert totals["one"] == 66067 and totals["two"] == 261 and totals["strict"]
    return dict(
        induced_through_four=totals["one"],
        strict_reductions=totals["strict"],
        two_arms_through_two=totals["two"],
    )


def sampled():
    rng = random.Random(347)
    for case in range(256):
        n = rng.choice((3, 4, 6, 9, 16, 63, 64, 65))
        arms = []
        for _ in range(2 + case % 3):
            degree = rng.choice((1, 2, max(1, n // 3)))
            arm = {
                2 * i: tuple(sorted(rng.sample(range(2 * n), degree))) for i in range(n)
            }
            arms.append(arm)
        check(tuple(arms))
    return 256


def traps():
    traps = {
        "skip-root": ({0: (0,)},),
        "path-only": ({0: (1, 2), 1: (0,), 2: (1,)},),
        "slot-resume": ({0: (3,), 1: (4,), 2: (0,), 3: (1, 2)},),
    }
    rejected = {}
    for fault, arms in traps.items():
        check(arms)
        broken = run(arms, fault=fault)
        assert broken != closure(arms)
        rejected[fault] = dict(correct=closure(arms)[0], broken=broken[0])
    arms = ({2: (3,)}, {1: (2,), 2: (1,)})
    check(arms)
    assert run(arms) == ((1, 2), (2, 1))
    # Same seven logical seeks. The higher bound at 2 now hits arm one exactly.
    arms = ({0: (1, 2, 3), 1: (0,), 2: (1, 3)}, {3: (0,)})
    assert check(arms) == (7, 7)
    trace = []
    run(arms, trace=trace)
    assert sum(row[-1] for row in trace) == 11
    assert sum(row[-1] for row in sparse(arms)[-1]) == 12
    return dict(
        mutants=rejected,
        same_union_calls=7,
        G_probes=11,
        K_probes=12,
        restored_order=[2, 1],
    )


def frontier():
    cases = 0
    for size in range(2, 9):
        states = set()
        for pattern in itertools.product(range(3), repeat=size - 2):
            arm = {i: [] for i in range(size)}
            arm[-1] = [0]
            parent = 0
            for i, state in enumerate(pattern + (2,), 1):
                arm[parent].append(i)
                if state != 2:
                    arm[i].append(parent)
                if state != 0:
                    parent = i
            arm[size - 1].append(size)
            snapshots = []

            def observe(active, path, roots):
                if len(active) == size:
                    assert active == list(range(size))
                    snapshots.append((path.snapshot(), roots.snapshot()))

            assert run((arm,), observe=observe) == closure((arm,))
            expected = (
                (0,) + tuple(i for i, t in enumerate(pattern, 1) if t) + (size - 1,),
                (0,)
                + tuple(i for i, t in enumerate(pattern, 1) if t == 2)
                + (size - 1,),
            )
            assert snapshots == [expected]
            states.add(expected)
            cases += 1
        assert len(states) == 3 ** (size - 2)
    return cases


class Cancelled(Exception):
    pass


class ReadFailure(Exception):
    pass


def aborts():
    # The first component closes before the larger component is opened.
    arms = ({0: (0,), 1: (2,), 2: (3,), 3: (4,), 4: (1,)},)
    checkpoints = []
    answer = run(arms, poll=checkpoints.append)
    assert answer == closure(arms)
    assert set(checkpoints) == {
        "reserved",
        "open",
        "visit",
        "seek",
        "merge",
        "close",
        "selected",
        "row",
        "finish",
    }
    for cut, stage in enumerate(checkpoints):
        faults = (Cancelled, ReadFailure) if stage == "seek" else (Cancelled,)
        for error in faults:
            published = []
            seen = []
            meter = Meter()

            def poll(tag):
                if len(seen) == cut:
                    raise error
                seen.append(tag)

            try:
                run(arms, poll=poll, meter=meter, commit=published.append)
            except error:
                assert not published and not meter.held
            else:
                raise AssertionError("injected error was lost")

    for room, closed in (
        (search_bytes(5, 1) - 1, 0),
        (search_bytes(5, 3), 1),
        (bitmap_bytes(5) + 5 * 32 - 1, 5),
    ):
        published = []
        meter = Meter(room)
        assert run(arms, meter=meter, commit=published.append) is None
        assert meter.closed == closed and not meter.held and not published
    published = []
    assert (
        run(arms, meter=Meter(bitmap_bytes(5) + 5 * 32), commit=published.append)
        == answer
    )
    assert published == [answer]
    return dict(
        cancellation_sites=len(checkpoints),
        read_failures=checkpoints.count("seek"),
        refusals=3,
    )


def boundaries():
    assert admit(MAX_RANKS + 1, 1 << 60) is None
    assert search_bytes(179616, 65535, PAGE) == 80684
    assert search_bytes(179616, 65535) == 600868
    assert search_bytes(179616, 1) == 56908
    assert search_bytes(179616, 179616, PAGE) == 115012
    assert search_bytes(1 << 22, 1 << 22, PAGE) == 2593312
    for n in (
        0,
        1,
        63,
        64,
        65,
        511,
        512,
        513,
        4095,
        4096,
        4097,
        65535,
        65536,
        65537,
        1 << 22,
        MAX_RANKS,
    ):
        assert admit(n, search_bytes(n, n)) == n
        if n:
            assert admit(n, search_bytes(n, n) - 1) == (n - 1 if n > 1 else None)
        if n > 65537:
            continue
        stack = Stack(n)
        selected = sorted(set(range(0, n, 137)) | set(range(max(n - 3, 0), n)))
        for i in selected:
            stack.push(i)
        for i in reversed(selected):
            assert stack.pop() == i
        assert stack.top() == -1
    n = 2 * PAGE + 1
    # One page suffices while every vertex closes immediately.
    shallow = {i: (i,) for i in range(n)}
    meter = Meter()
    assert run((shallow,), meter=meter, row_bytes=0)
    assert meter.peak == search_bytes(n, n, PAGE)
    # A separate claimant takes all slack before the next page charge.
    deep = {x: ((x + 1) % n,) for x in range(n)}
    meter = Meter()
    published = []

    def pressure(tag):
        if tag == "grow":
            meter.limit = meter.held

    assert run((deep,), meter=meter, poll=pressure, commit=published.append) is None
    assert meter.high == meter.allocated == PAGE and not published and not meter.held
    assert meter.capacity == n
    # The second DFS reuses an allocated page, including old bucket numbers.
    cycles = {i: ((i + 1) % (PAGE + 1),) for i in range(PAGE + 1)}
    cycles.update({i + PAGE + 1: (j[0] + PAGE + 1,) for i, j in cycles.items()})
    grows = []
    meter = Meter()
    assert run((cycles,), meter=meter, poll=grows.append, row_bytes=0)
    assert grows.count("grow") == 1 and meter.high == PAGE + 1
    assert meter.peak == search_bytes(len(cycles), len(cycles), 2 * PAGE)
    n = 65536
    ring = {x: ((x + 1) % n,) for x in range(n)}
    meter = Meter()
    rank_order = tuple(range(n))
    assert run((ring,), meter=meter) == (rank_order, rank_order)
    assert meter.high == meter.depth == meter.allocated == n and meter.bucket == 64
    limited = Meter(search_bytes(n, n - 1))
    assert run((ring,), meter=limited) is None and limited.high == n - 1
    assert run((), meter=Meter(0)) == ((), ())
    assert run((ring,), meter=Meter(bitmap_bytes(n) + 32 * n - 1)) is None
    return dict(
        active=n,
        ring_peak=meter.peak,
        insufficient=limited.high,
        page_growths=grows.count("grow"),
        max_bucket=meter.bucket,
    )


def allocation_examples():
    cases = []
    for n, c in (
        (1, 1),
        (64, 64),
        (65535, 65535),
        (65536, 65536),
        (179616, 1),
        (179616, 65535),
        (179616, 179616),
    ):
        k = 2 * bitmap_bytes(n) + 2 * ((n + 63) // 64) + 14 * c if c < 65536 else None
        full = search_bytes(n, c)
        initial = search_bytes(n, c, min(PAGE, c))
        assert admit(n, full) == c and admit(n, full - 1) == (c - 1 or None)
        assert initial <= full
        cases.append(dict(n=n, c=c, K=k, G_initial=initial, G_full=full))
    return cases


def core():
    return dict(
        allocation=allocation_examples(),
        aborts=aborts(),
        examples=traps(),
        patterns=frontier(),
        limits=boundaries(),
        seeded=sampled(),
        exhaustive=exhaustive(),
    )
