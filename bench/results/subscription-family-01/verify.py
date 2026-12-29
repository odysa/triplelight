"""Read an explicit certificate. No generator or third-party modules are imported."""

import json
import sys
from bisect import bisect_left
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import bounds
from model import VERTICES, Trace, best, fixed


def unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("duplicate field")
    return result


def decode(line):
    return json.loads(line, object_pairs_hook=unique)


def schedules(trace, packet, shared, bridges):
    def starts(ids):
        assert type(ids) is list and all(
            type(i) is int and i in trace.stays for i in ids
        )
        assert ids == sorted(set(ids))
        return set(ids)

    fixed = starts(packet["fixed"])
    assert bridges <= fixed and all(trace.columns[c] <= fixed for c in shared)

    def expand(name):
        assert len(packet[name]) == 7
        plans = []
        for extra in packet[name]:
            selected = starts(extra)
            assert not fixed & selected
            plans.append(fixed | selected)
        return plans

    primary, alternative = expand("primary"), expand("alternative")
    assert trace.marginals(primary) == trace.marginals(alternative)
    return primary, alternative


def couplings(trace, k, rows, primary, alternative):
    early = {row["gaps"][2] for row in rows}
    late = {row["gaps"][3] for row in rows}
    for plans, exceptions in ((primary, late), (alternative, early)):
        for t, counts in enumerate(zip(*map(trace.loads, plans), strict=True)):
            assert sum(counts) <= 7 * k
            if t in exceptions:
                assert max(counts) > k
                if plans is primary:
                    assert sum(counts) == 7 * k and all(
                        (x - k) % 2 == 0 for x in counts
                    )
            else:
                assert max(counts) <= k
            if plans is primary:
                assert 0 < counts[-1] <= k


def localized(trace, k, rows, joins, primary, optimum):
    full = primary[-1]
    cold = trace.bill(set())
    assert trace.bill(full) == optimum
    assert sum(trace.bill(s) for s in primary) == 7 * optimum - 2 * len(rows)
    for j, row in enumerate(rows):
        inside = {i for i, (a, _) in trace.stays.items() if bisect_left(joins, a) == j}
        witness = [(s & inside) | (full - inside) for s in primary]
        assert sum(trace.bill(s) for s in witness) == 7 * optimum - 2
        u, v = row["gaps"][2:]
        for plans, target in ((primary, 2), (witness, 2), ([full] * 7, 0)):
            marginal = trace.projected(plans, u, v)
            scores = [fixed(marginal, k, 7, a, b) for a, b in VERTICES]
            if target:
                assert scores == [-2, -2, 0, 0, 2]
            else:
                assert max(scores) <= 0
            assert best(marginal, k, 7, 2, 2, 3) == target
    return cold


def verify(packet):
    if not __debug__:
        raise RuntimeError("assertions required")
    assert set(packet) == {
        "capacity",
        "events",
        "lengths",
        "joins",
        "rows",
        "fixed",
        "primary",
        "alternative",
    }
    k, rows, joins = packet["capacity"], packet["rows"], packet["joins"]
    n = len(rows)
    assert type(k) is int and k >= 4 and k % 2 == 0
    assert n >= 2
    r = (k - 2) // 2
    assert len(packet["events"]) == n * (18 + 7 * r)
    trace = Trace(packet["events"], packet["lengths"])
    bridges, shared = bounds.layout(trace, k, rows, joins)
    primary, alternative = schedules(trace, packet, shared, bridges)
    couplings(trace, k, rows, primary, alternative)
    optimum = 45 * n + 5 * r
    cold = localized(trace, k, rows, joins, primary, optimum)
    assert cold == n * (55 + 21 * r)
    for t in joins:
        crossing = min(i for i in bridges if trace.spans(i, t))
        assert trace.bill(primary[-1] - {crossing}) == optimum + 3
    frontier = bounds.check_all(trace, k, rows, joins, bridges, cold, optimum)
    return {
        "capacity": k,
        "copies": n,
        "width": trace.width,
        "events": len(packet["events"]),
        "batches": len(trace.batches),
        "requests": len(trace.requests),
        "stays": len(trace.stays),
        "bridges_per_boundary": k - 2,
        "minimum_loss_on_omission": 3,
        "cold": cold,
        "primary_bills": [trace.bill(s) for s in primary],
        "optimum": optimum,
        "bound_by_support_size_in_sevenths": frontier,
        "gap_after_ceiling": 2 * n // 7,
        "local_certificates": 2 * n,
        "unsplit_subsets_checked": (1 << n) if n <= 4 else 0,
    }


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2:
        raise SystemExit("use python3 -IBS -Werror verify.py certificates.jsonl")
    cases = [
        verify(decode(line)) for line in Path(sys.argv[1]).read_text().splitlines()
    ]
    assert [(x["capacity"], x["copies"]) for x in cases] == [(4, 2), (64, 2), (64, 4)]
    print(json.dumps(cases, sort_keys=True, indent=2))
