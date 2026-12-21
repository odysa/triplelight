"""Logical checks for bounded OPTIONAL correction by two ordered root streams."""

import argparse
from bisect import bisect_left
from collections import Counter
from io import BytesIO
from itertools import product
import json
from pathlib import Path

from factor_scope import (MANIFEST, RECEIPTS, STRATA, digest, labels, mirror, observations_for,
                          parse, pinned, relevant, require, screen, variables)


def forced(left, right, binary, final, guards):
    """Exact forced costs from degree vectors. All guard patterns exist."""
    if not any(left):
        return 1, 1
    direct = 1 + (2 + binary + guards) * sum(a > 0 for a in left)
    extra = 1 + 2 * sum(b > 0 for b in right)
    extra += sum(1 + guards * (a > 0) for a, b in zip(left, right, strict=True) if b > 1)
    return direct + int(not final or not left[-1]), extra + int(not final or not right[-1])


def leap(left, right, binary, final, guards, repair=True):
    """Ordered key positions model all gaps, with an optional virtual maximum key."""
    total, probes = sum(left), 1
    if not total:
        return 0, 1
    lists = [[i for i, degree in enumerate(source) if degree] for source in (left, right)]
    keys = len(left)
    last = keys - 1 if final else None
    previous, target, side = None, 0, 0
    while True:
        support = lists[side]
        found = bisect_left(support, target)
        probes += 1
        if found == len(support):
            break
        key = support[found]
        if key == previous:
            probes += 1
            if right[key] > 1:
                probes += binary + guards
                total += left[key] * (right[key] - 1)
            if key == last:
                break
            target, previous = key + 1, None
        elif repair and key == last and side == 1:
            probes += 1
            if right[key] > 1:
                probes += 1 + guards * (left[key] > 0)
                total += left[key] * (right[key] - 1)
            break
        else:
            target = previous = key
        side = 1 - side
    return total, probes


def exhaustive():
    outcomes = Counter()
    for binary in (0, 1):
        for left in product(range(2 + binary), repeat=4):
            for right in product(range(3), repeat=4):
                expected = sum(a * max(b, 1) for a, b in zip(left, right, strict=True))
                for final, guards in product((False, True), (0, 1, 2, 14)):
                    case = left, right, binary, final, guards
                    best = min(forced(*case))
                    value, work = leap(*case)
                    old, raw = leap(*case, repair=False)
                    require(old == value == expected and 2 * work <= 3 * best)
                    outcomes["assignments"] += 1
                    outcomes["fewer" if work < best else "more" if work > best else "equal"] += 1
                    outcomes["tight"] += int(2 * work == 3 * best)
                    outcomes["violations_without_final_rule"] += int(2 * raw > 3 * best)
    return outcomes


def components(query):
    """Static eligibility assumes resolved constants and a nonempty anchor."""
    mandatory, groups = parse(query)
    tags = labels(mandatory, groups)
    if "eligible" not in tags:
        return None
    optional = [a for arm, _ in groups for a in arm]
    count = 0
    for i, base in enumerate(mandatory):
        root_or_leaf = set(variables(base))
        # The shape proof has already enforced global leaf privacy.
        if any(j != i and root_or_leaf.intersection(variables(a)) for j, a in enumerate(mandatory)):
            continue
        private = [a for a in optional if root_or_leaf.intersection(variables(a))]
        if sum(len(variables(a)) == 2 for a in private) == 1:
            count += 1
    return count


def check_meetings(query, text, plan):
    """Reconstruct meeting and correction counts independently of native key order."""
    mandatory, groups = parse(query)
    require(len(groups) == 1 and len(groups[0][0]) == 1)
    edge = groups[0][0][0]
    shared = [a for a in mandatory if set(variables(a)).intersection(variables(edge))]
    require(len(shared) == 1)
    base = shared[0]
    root, = set(variables(base)).intersection(variables(edge))

    def degrees(pattern):
        key = pattern.index(root)
        other = pattern[2 - key]
        column = 2 - key
        values = Counter()
        for line in BytesIO(text):
            terms = line.split()
            if terms[1] == pattern[1] and (other.startswith(b"?") or terms[column] == other):
                values[terms[key]] += 1
        return values

    left, right = degrees(base), degrees(edge)
    both = left.keys() & right.keys()
    require(plan["meetings"] == len(both))
    require(plan["repeated"] == plan["corrections"] == sum(right[key] > 1 for key in both))


def applicability(root, receipts):
    pool = pinned(root)
    ids, jena, known = observations_for(pool, receipts)
    panel = {case.key for _, case, _ in screen(pool, receipts)}
    results = Counter()
    crosscheck = {"intersection": Counter(), "earlier_screen": Counter(), "overlap": Counter()}
    selected = []
    for c in relevant(pool):
        n = components(c.query)
        if n is None:
            continue
        results["eligible"] += 1
        for section, included in (("intersection", n), ("earlier_screen", c.key in panel),
                                  ("overlap", n and c.key in panel)):
            if not included:
                continue
            tally = crosscheck[section]
            result = jena[c.key]
            if isinstance(result, list):
                require(result[0] == known[c.key])
                tally["equal_lengths"] += 1
                tally["rows"] += result[0]
            else:
                tally[result] += 1
        if n:
            selected.append(bytes.fromhex(digest(mirror(c.query))))
            results["components"] += n
            results["prior_select_resource_limit"] += int(ids[c.key] in ("memory_limit", "timeout"))
            results["known_lengths"] += int(known[c.key] is not None)
            results["in_prior_screen"] += int(c.key in panel)
            tags = labels(*parse(c.query))
            results[next(k for k in STRATA if k in tags)] += 1
    return dict(manifest=MANIFEST, reports=RECEIPTS, mirrors=digest(b"".join(sorted(selected))),
                assigned=len(selected), totals=results, prior_jena=crosscheck)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pinned", type=Path, help="local verified source checkout for static scope")
    args = parser.parse_args()
    result = dict(exhaustive=exhaustive())
    if args.pinned:
        frozen = Path(__file__).resolve().parents[2] / "results/vldb-wave75"
        result["scope"] = applicability(args.pinned, frozen)
    print(json.dumps(result, indent=2, sort_keys=True))
