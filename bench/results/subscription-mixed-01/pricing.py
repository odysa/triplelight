"""Check a finite price on the entire relaxed state space, independently of discovery."""

from collections import defaultdict
from itertools import accumulate

from polynomial import evaluate_polynomial


class Inadmissible(ValueError):
    """A trial leaves the nonnegative price or submodular region."""


def events(p):
    """Index each legal stay by its destination event and word row."""
    groups = {}
    for dest in sorted(p.before):
        t, key = p.items[dest]
        band, col = divmod(key, p.w)
        groups.setdefault((t, col), {})[band] = p.before[dest]
    assert sum(map(len, groups.values())) == len(p.after)
    return groups


def compile_rows(p, rows):
    """Build the local charge at each possible incoming hit mask."""
    assert not p.rows and p.h == 2
    groups = events(p)
    markers = {min(ids.values()) for ids in groups.values()}
    tables = defaultdict(lambda: [0] * 4)
    rhs = 0
    for weight, cuts, tags in rows:
        assert type(weight) is int and weight > 0
        assert len(cuts) in (1, 2) and cuts == sorted(set(cuts))
        assert all(type(t) is int and 0 <= t < len(p.batches) for t in cuts)
        assert tags == sorted(set(tags)) and set(tags) <= markers
        assert all(type(j) is int for j in tags)
        marked = set(tags)
        rhs += weight * ((p.slots * len(cuts) + len(marked)) // 2)
        for key, ids in groups.items():
            hit_weights = [0, 0]
            for band, src in ids.items():
                span = p.span(p.after[src])
                hit_weights[band] = sum(t in span for t in cuts)
            bit = int(min(ids.values()) in marked)
            if not any(hit_weights):
                assert not bit
                continue
            a, b = hit_weights
            for mask, charge in enumerate((0, a, b, a + b)):
                tables[key][mask] += weight * ((charge + bit) // 2)
    return dict(tables), rhs


def incoming(p, rates, tables, rhs):
    """Four-state DP per column. Charge a write at a hit whose source was a miss."""
    assert not p.rows and p.h == 2
    prefix = list(accumulate(rates, initial=0))
    total = -p.slots * sum(rates) - rhs
    for col, timeline in enumerate(p.cohorts):
        best = {0: 0}
        for t, request in timeline.items():
            need = sum(1 << b for b in request)
            actions = [(0, 0)]
            for band, dest in request.items():
                if dest in p.before:
                    start = p.items[p.before[dest]][0]
                    fee = prefix[t] - prefix[start] + 8 * (dest in p.taxed)
                    actions += [
                        (mask | (1 << band), cost + fee) for mask, cost in actions
                    ]
            extra = tables.get((t, col), (0, 0, 0, 0))
            after = {}
            for hits, price in actions:
                service = min(3, 2 * (need ^ hits).bit_count())
                for previous, cost in best.items():
                    writes = (hits & ~previous).bit_count()
                    state = (previous & ~need) | hits
                    trial = cost + price + extra[hits] + 8 * (service + writes)
                    if state not in after or trial < after[state]:
                        after[state] = trial
            best = after
        total += min(best.values())
    return total


def evaluate(p, z, direction, step):
    """Return an integer numerator in eighths and the largest added product price."""
    assert type(step) is int and step >= 0
    changes = direction["prices"]
    assert changes == sorted(changes) and len(dict(changes)) == len(changes)
    rates = z.copy()
    for t, delta in changes:
        assert type(t) is type(delta) is int and 0 <= t < len(rates)
        rates[t] += step * delta
    tables, rhs = compile_rows(p, direction["rows"])
    if min(rates) < 0:
        raise Inadmissible("negative capacity price")
    peak = 0
    for key, table in tables.items():
        a, b, c, d = (step * value for value in table)
        peak = max(peak, d - b - c + a)
        tables[key] = (a, b, c, d)
    if peak > 8:
        raise Inadmissible("outside submodular budget")
    return incoming(p, rates, tables, step * rhs), peak


def trials(p, z, direction):
    ledger = {}
    for step in (1, 2, 4, 8):
        try:
            score, peak = evaluate(p, z, direction, step)
            assert evaluate_polynomial(p, z, direction, step) == (score, peak)
            ledger[str(step)] = {"eighths": score, "peak_product_eighths": peak}
        except Inadmissible as exc:
            ledger[str(step)] = {"rejected": str(exc)}
    return ledger


def trajectory(p, selected):
    """Bill a complete path, permitting loads greater than K in individual histories."""
    assert selected <= p.after.keys()
    hits = {p.after[j] for j in selected}
    delta = [0] * len(p.batches)
    for j in selected:
        start, key = p.items[j]
        end, other = p.items[p.after[j]]
        assert start < end and key == other
        assert not (start < p.switch <= end and key in p.dirty)
        delta[start] += 1
        delta[end] -= 1
    service = sum(
        p.pay([p.items[j][1] for j in batch if j not in hits]) for batch in p.batches
    )
    writes = len(selected - hits)
    validation = len(hits & p.taxed)
    load = list(accumulate(delta))
    assert load[-1] == 0 and validation == load[p.switch - 1]
    return service + writes + validation, load
