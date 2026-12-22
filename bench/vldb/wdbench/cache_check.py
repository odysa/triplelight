"""Audit every sampled frame menu by enumerating starts and solving endpoint recurrences."""
from bisect import bisect_left, bisect_right
from collections import Counter
from functools import lru_cache

from audit_pack import require
from cache_quota import BOUNDS, RULES
from frame_cache import Domain, Hit
from source_cache import MODELS, legal, population, repeated
from source_screen import signature


def counts(axis, demand, cap):
    """For each new end, take the earliest feasible previous end. Do the reverse too."""
    i, j = demand
    left, right = [0]*(j-i+1), [0]*(j-i+1)
    for stop in range(i+1, j+1):
        start = bisect_left(axis, axis[stop]-cap, i, stop)
        require(start < stop, "infeasible frame")
        left[stop-i] = left[start-i]+1
    for start in range(j-1, i-1, -1):
        stop = bisect_right(axis, axis[start]+cap, start+1, j+1)-1
        require(start < stop, "infeasible reverse frame")
        right[start-i] = right[stop-i]+1
    require(left[-1] == right[0], "inconsistent read recurrence")
    return left, right


def check_options(axis, domain, hits, header):
    """Compare every reduced option to minima from an independent exhaustive start sweep."""
    a, b = domain.span
    n = b-a
    prefix, suffix, savings = [0]*(n+1), [0]*(n+1), [0]*(n+1)
    total = 0
    for hit in hits:
        lo, hi = hit.demand
        l, r = counts(axis, hit.demand, hit.cap)
        total += l[-1]
        for end in range(a, b+1):
            at = min(hi, max(lo, end))-lo
            prefix[end-a] += l[at]
            suffix[end-a] += r[at]
        for frame in range(max(hit.visible[0], a), min(hit.visible[1], b)):
            savings[frame-a+1] += axis[frame+1]-axis[frame]
    for i in range(n):
        savings[i+1] += savings[i]
    # With the left end fixed, a later end with unchanged residual reads
    # is more expensive. Try the first unrestricted and first visible end
    # of every constant-count run, including runs already entered.
    stop = [n]*(n+1)
    for i in range(n-1, -1, -1):
        stop[i] = stop[i+1] if suffix[i] == suffix[i+1] else i
    expected = {}

    def present(delta, paid, amount):
        for start in range(n):
            value = axis[a+start]+paid-header
            end = bisect_left(axis, value, a+start+1, b+1)-a
            if (end <= n and axis[a+end] == value and savings[end]-savings[start] == amount
                    and total-prefix[start]-suffix[end] == delta):
                return True
        return False

    def offer(i, j):
        delta = total-prefix[i]-suffix[j]
        saved = savings[j]-savings[i]
        price = header+axis[j+a]-axis[i+a]
        for flag in {False, bool(saved)}:
            key = delta, flag
            if key not in expected or expected[key][0] > price:
                expected[key] = price, set()
            if expected[key][0] == price:
                expected[key][1].add(saved)

    for i in range(n):
        visible = bisect_right(savings, savings[i])
        j = i+1
        while j <= n:
            offer(i, j)
            if j < visible <= stop[j]:
                offer(i, visible)
            j = stop[j]+1
    result = {}
    for rule in RULES:
        if rule == "whole":
            whole = [] if not n else [(total-prefix[0]-suffix[n], header+axis[b]-axis[a], savings[n])]
            options = domain.options(hits, header, whole=True)
            require(options == whole, "invalid whole-span offer")
        else:
            options = domain.options(hits, header)
            prices = {}
            for gain, paid, amount in options:
                cost, feasible = expected[gain, bool(amount)]
                # A costlier offer with no guaranteed hit is harmless if a
                # cheaper one with the same benefit guarantees a hit. Validate
                # the dominated offer separately instead of conflating the two.
                if not amount and cost <= paid:
                    require(present(gain, paid, amount), "unattainable zero-saving offer")
                else:
                    require(cost == paid and amount in feasible, "unattainable saving")
                for flag in {False, bool(amount)}:
                    prices[gain, flag] = min(paid, prices.get((gain, flag), paid))
            require(prices == {k: q[0] for k, q in expected.items()}, "lost minimum")
        result[rule] = options
    return result


def verify_menus(axis, requests, archive):
    groups = repeated(requests)
    require(archive["population"] == population(axis, requests, groups), "changed demand")
    results = Counter()

    @lru_cache(maxsize=128)
    def solve(span, hits):
        results["interval_sets"] += 1
        results["starts"] += span[1]-span[0]
        return check_options(axis, Domain(axis, *span), hits, archive["header"])

    # Backward grouping provides a second check for all one-off sources.
    @lru_cache(maxsize=1024)
    def reverse(span, cap):
        start, end = span
        n = 0
        while start < end:
            prev = bisect_left(axis, axis[end]-cap, start, end)
            require(prev < end, "invalid cap")
            end, n = prev, n+1
        return n

    for name in MODELS:
        data = archive["models"][name]
        domains = [legal(group, requests, name) for group in groups]
        for key in sorted(data["trace"], key=int):
            for bound in BOUNDS:
                observed = data["trace"][key][bound]
                hits = [r.hit(int(key), name == "edges", bound == "guaranteed") for r in requests]
                require(sum(reverse(h.demand, h.cap) for h in hits) == observed["uncached"],
                        "cold call discrepancy")
                results["uncached_requests"] += len(hits)
                rows = []
                for span, group in zip(domains, groups, strict=True):
                    later = [hits[i] for i in group[1:]]
                    # Normalize only redundant cap values for local memoization.
                    clips = tuple(Hit(h.demand, h.visible,
                                      min(h.cap, axis[h.demand[1]]-axis[h.demand[0]])) for h in later)
                    rows.append(solve(span, clips))
                for rule in RULES:
                    tag = signature(sorted(r[rule] for r in rows))
                    require(tag == observed[rule] and tag in archive["menus"], "price menu identity")
                    results["menus"] += 1
    return dict(results)


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    from cache_replay import ARCHIVE, read, replay
    from paired_geometry import capture, sparse
    from paired_scope import pinned
    from source_cache import complete
    from source_screen import verify

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("store", type=Path)
    parser.add_argument("archive", type=Path, nargs="?", default=ARCHIVE)
    args = parser.parse_args()
    data = read(args.archive)
    replay(data)
    pool = pinned(args.source)
    native, tables, identity = capture(pool, args.store)
    terms, records = sparse(args.store, tables, identity, 0)
    _, owners = verify(pool, native[0], tables[0], identity, terms, records[0][0])
    print(json.dumps(verify_menus(native[0], complete(pool, native[0], owners), data), sort_keys=True))
