"""Measure syntactic eligibility for feeding ordered unary intersections into OPTIONAL."""

import argparse
from collections import Counter
import json
from pathlib import Path

from factor_scope import (MANIFEST, RECEIPTS, digest, labels, mirror, observations_for, parse, pinned,
                          relevant, require, variables)
from factor_verified import LENGTHS, assignment


def components(query):
    left, arms = parse(query)
    if "eligible" not in labels(left, arms):
        return
    for root in sorted({v for a in left for v in variables(a)}):
        base = [a for a in left if root in variables(a)]
        if not 2 <= len(base) <= 8 or not all(len(variables(a)) == 1 for a in base):
            continue
        groups = [arm for arm, _ in arms if any(root in variables(a) for a in arm)]
        keys = [(a[1], a[0] == root) for arm in groups for a in arm if len(variables(a)) == 2]
        if not keys:
            continue
        roles = {a[0] == root for a in base}
        direction = "mixed" if len(roles) == 2 else "pos" if True in roles else "spo"
        yield len(base), direction, int(len(set(keys)) < len(keys)), int(any(len(arm) > 1 for arm in groups))


def census(root, receipts):
    pool = pinned(root)
    ids, jena, counts = observations_for(pool, receipts)
    complete = {job.query: job.source for job in assignment(root, receipts)}
    selected, widths, directions, statuses, independent = (Counter() for _ in range(5))
    mirrors = []
    for case in relevant(pool):
        components_here = list(components(case.query))
        if not components_here:
            continue
        request = mirror(case.query)
        mirrors.append(bytes.fromhex(digest(request)))
        selected["requests"] += 1
        selected["components"] += len(components_here)
        selected["aliases"] += int(any(a for _, _, a, _ in components_here))
        selected["grouped"] += int(any(g for _, _, _, g in components_here))
        for n, direction, _, _ in components_here:
            widths[n] += 1
            directions[direction] += 1
        expected = counts[case.key]
        result = ids[case.key]
        statuses["typed" if isinstance(result, list) else result] += 1
        if expected is not None:
            selected["complete_lengths"] += 1
        if request in complete:
            require(expected is not None)
            source = complete[request]
            if source == "typed":
                require(isinstance(jena[case.key], list) and jena[case.key][0] == expected)
            else:
                require(jena[case.key] == "unsupported_bnode")
            independent[source] += 1
            independent[f"{source}_rows"] += expected
    return dict(manifest=MANIFEST, references=dict(RECEIPTS, **{"derived-counts.json": LENGTHS}),
                totals=selected, mirrors=digest(b"".join(sorted(mirrors))), controls=independent,
                prior_select=statuses, widths=widths, directions=directions)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("queries", type=Path)
    parser.add_argument("receipts", type=Path)
    args = parser.parse_args()
    print(json.dumps(census(args.queries, args.receipts), indent=2, sort_keys=True))
