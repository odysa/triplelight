"""Independent replay model for first-label mask clears and exact partial scans."""
from fractions import Fraction
import json

from .chunk_model import estimate as terminal_only, witness
from .sign_prefix import Plan, compositions

ARMS = ("mask-price", "mask-certified", "mask-prefix", "mask-budget", "mask-interleave", "mask-eager")


def eager_budget(d, n):
    """Largest prefix count that still funds every possible unresolved split."""
    h = d-d//32-(d+31)//32
    base = d+2*((n+31)//32)
    lo, hi = 0, h
    while lo < hi:
        e = (lo+hi+1)//2
        worst = 4*(d//32)+e+(h-e)//2
        if 565*worst <= 114*base:
            lo = e
        else:
            hi = e-1
    return lo


def policy(weights, rule):
    """Compute a feasible interval from positions and signs without replaying chains."""
    if rule not in ARMS:
        raise ValueError("unknown mask rule")
    d = len(weights)
    n = sum(map(abs, weights))
    total = d + 3*n
    known = [0, 0]
    counts = [0, 0]
    hidden = [[], []]
    first = [0, 0]
    limit = d
    eager = eager_budget(d, n) if rule == "mask-eager" else 0
    reads = words = through = 0
    decision = None
    # Determine the first sign prefix that suffices for all completions.
    # The runtime checks only at 31 bits, just before another full-word write.
    for i, w in enumerate(weights):
        if type(w) is not int or not w:
            raise ValueError("nonzero signed weights required")
        side = int(w > 0)
        counts[side] += 1
        if i % 32 in (0, 31):
            known[side] += abs(w)
            first[side] += i % 32 == 0
        elif side and reads < eager:
            known[side] += w
            reads += 1
            through = i+1
        else:
            hidden[side].append(i)
            known[side] += 1
        if rule in ("mask-prefix", "mask-budget", "mask-interleave", "mask-eager") and limit == d:
            lo = counts[1]+3*known[1]
            hi = total-counts[0]-3*known[0]
            if (lo*2 > total) == (hi*2 > total):
                limit = min(d, (i+1)//32*32+31)
                if limit < d:
                    decision = lo*2 > total
        if i+1 == limit:
            break

    if limit == d:
        pending = list(map(len, hidden))
        side = int(pending[1] <= pending[0])
        if rule == "mask-price":
            reads = pending[side]
            words = d//32
            known[side] += sum(abs(weights[i])-1 for i in hidden[side])
            pending[side] = 0
        else:
            decision = witness(counts, n, known, pending)
            if decision is None:
                for probe, allowance, protect in passes(d, n, counts, known, pending, first, side, rule):
                    # Probe positions are in first-occurrence order. A complete
                    # word must be loaded before any of its interior positions.
                    # A failed limited scan can spend a word even on a chunk
                    # without a probe. Reconstruct its last loaded word from
                    # the remaining credit.
                    loaded = used = 0
                    skip = through//32 if probe else 0
                    order = hidden[probe]
                    if protect:
                        order = sorted(order+hidden[1-probe][:protect],
                                       key=lambda i: (i//32, (weights[i] > 0) == probe, i))
                    for i in order:
                        need = min(i//32+1, d//32)-skip
                        if used+need+1 > allowance:
                            break
                        loaded = need
                        used += 1
                        observed = int(weights[i] > 0)
                        pending[observed] -= 1
                        known[observed] += abs(weights[i])-1
                        decision = witness(counts, n, known, pending)
                        if decision is not None:
                            break
                    if decision is None:
                        loaded = max(loaded, min(d//32-skip, allowance-used-1))
                    words += loaded
                    reads += used
                    if decision is not None:
                        break
        if 0 in pending:
            resolved = pending.index(0)
            known[1-resolved] = n-known[resolved]

    positives = sum(w > 0 for w in weights)
    retained = sum(w for w in weights if w > 0)
    score = positives+3*retained
    flip = 2*score > total
    if rule != "mask-price" and decision is not flip:
        raise AssertionError("observed sign is not an exact certificate")
    marked = n-retained if flip else retained
    labels = d-positives if flip else positives
    selected = counts[int(not flip)]
    oracle = d+2*((n+31)//32)+min(score, total-score)
    work = oracle+3*(limit//32)+reads+words
    if 94*work > 113*oracle or rule != "mask-price" and 565*work > 679*oracle:
        raise AssertionError("mask bound failed")
    plan = Plan(limit, *known, flip, marked)
    stats = dict(indexed_labels=limit, selected_labels=selected, marked_labels=labels, marked_rows=marked,
                 weight_reads=reads, weight_chunks=words, index_words=limit//32, oracle=oracle, total=work)
    return plan, stats


def passes(d, n, counts, known, pending, first, smaller, rule):
    # The incumbent's inspected sign before removing the extra mask counts.
    old = int(pending[1]+first[1] <= pending[0]+first[0])
    protect = 0
    if rule in ("mask-budget", "mask-interleave") and old != smaller:
        minimum = min(c+3*m for c, m in zip(counts, known, strict=True))
        base = d+2*((n+31)//32)+minimum
        budget = 114*base//565 - 4*(d//32)
        if budget < pending[smaller]:
            raise AssertionError("insufficient credit for mandatory fallback")
        if pending[old] <= budget:
            smaller = old
        elif rule == "mask-interleave":
            protect = budget-pending[smaller]
        elif budget > pending[smaller]:
            yield old, budget-pending[smaller], 0
    # Any finite upper bound that covers a full scan suffices here.
    yield smaller, 2*d+1, protect


def family(m, certified):
    weights = ([-1]+[1]*15+[-1]*16)*m
    if certified:
        weights[30] -= 8*m//3+1
    return weights


def obstruction(m, heavy):
    if not m or m % 2:
        raise ValueError("positive even group count required")
    weights = family(m, False)
    for c in range(m//2):
        weights[c*32+16] = 1
    if not 0 <= heavy < len(weights) or heavy % 32 in (0, 31):
        raise ValueError("choose an unmeasured label")
    weights[heavy] *= 4*m//3+2
    return weights


def audit(limit=10):
    better = {arm: 0 for arm in ARMS}
    worse = better.copy()
    checked = changes = 0
    example = None
    for n in range(1, limit+1):
        for weights in compositions(n):
            _, old = terminal_only(weights, "certified")
            for rule in ARMS:
                _, result = policy(weights, rule)
                delta = result["total"]-old["total"]
                better[rule] += delta < 0
                worse[rule] += delta > 0
                if rule == "mask-certified" and delta > 0 and example is None:
                    example = dict(weights=weights, old=old["total"], new=result["total"])
            checked += 1

    tight, lower = [], []
    for m in (1, 2, 3, 7, 16, 32, 64, 256):
        for full, rule in ((True, "mask-price"), (False, "mask-prefix")):
            _, report = policy(family(m, not full), rule)
            ratio = Fraction(report["total"], report["oracle"])
            if full and ratio != Fraction(113, 94):
                raise AssertionError("complete witness is not tight")
            tight.append(dict(m=m, rule=rule, ratio=str(ratio), **report))
        if m % 2:
            continue
        # On the all-unit transcript, the old arm inspects positives
        # and the new arm inspects negatives. Move the excess to several
        # positions to check the utility and the cost of speculative reads.
        for heavy in (1, 30, 43, 32*m-17, 32*m-2):
            weights = obstruction(m, heavy)
            _, old = terminal_only(weights, "certified")
            _, prefix = policy(weights, "mask-prefix")
            _, budget = policy(weights, "mask-budget")
            _, interleave = policy(weights, "mask-interleave")
            lower.append(dict(m=m, heavy=heavy, old=old["total"], new=prefix["total"],
                              budget=budget["total"], delta=prefix["total"]-old["total"],
                              budget_delta=budget["total"]-old["total"], interleave=interleave["total"],
                              interleave_delta=interleave["total"]-old["total"]))
            if heavy == 1 and prefix["total"]-old["total"] < 29*m//2-1:
                raise AssertionError("regret witness too small")

    # Exercise partial final chunks and both threshold polarities.
    for d in (30, 31, 32, 33, 62, 63, 64, 65, 97):
        for j in range(d):
            for invert in (1, -1):
                weights = [invert*(1 if i % 3 else -1)*(d+1 if i == j else 1) for i in range(d)]
                for rule in ARMS:
                    policy(weights, rule)
                    changes += 1
    return dict(compositions=checked, rows_through=limit, lower_work=better, higher_work=worse,
                regression=example, witnesses=tight, tradeoffs=lower, boundaries=changes)


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, indent=2))
