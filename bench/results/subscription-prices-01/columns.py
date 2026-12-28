"""Optimize priced intervals with last-hit memory and derive conditional minima."""

from itertools import accumulate, product


def relax(table, key, score, prev, hits):
    value = table.get(key)
    if value is None or score < value[0]:
        table[key] = (score, [(prev, hits)])
    elif value[0] == score:
        value[1].append((prev, hits))


def decisions(problem, times, penalties, rows):
    """Return the cost and tied incoming arcs for every reachable last-hit state."""
    dist = {0: 0}
    layers = []
    for t, event in times.items():
        choices = []
        # Pick hits at their destinations, charging a write there iff their
        # preceding request was a miss. A last hit may drop a word for free.
        for flags in product((False, True), repeat=len(event)):
            chosen = frozenset(j for j, flag in zip(event.values(), flags) if flag)
            if not chosen <= problem.before.keys():
                continue
            bills = sum(penalties[j] for j in chosen)
            misses = sum(j not in chosen and (t, b) not in rows for b, j in event.items())
            bills += 8 * min(problem.h + 1, 2 * misses)
            state = sum(1 << b for b, j in event.items() if j in chosen)
            choices.append((state, chosen, bills))
        clear = ~sum(1 << b for b in event)
        table = {}
        for previous, value in dist.items():
            for new, chosen, bills in choices:
                score = value + bills + 8 * (new & ~previous).bit_count()
                relax(table, (previous & clear) | new, score, previous, chosen)
        layers.append({key: row[1] for key, row in table.items()})
        dist = {key: row[0] for key, row in table.items()}
    fee = min(dist.values())
    layers.append({0: [(k, frozenset()) for k, v in dist.items() if v == fee]})
    return fee, layers


def merge(tab, k, profile):
    tab[k] = profile if k not in tab else tab[k] & profile


def implications(layers):
    """All intervals mandatory and those mandatory given any one hit."""
    through = {}
    forward = [{0: frozenset()}]
    for arcs in layers:
        before = forward[-1]
        here = {}
        for key, incomings in arcs.items():
            for prev, labels in incomings:
                merge(here, key, before[prev] | labels)
        forward.append(here)
    must = forward.pop()[0]
    suffix = {0: frozenset()}
    for arcs, before in zip(reversed(layers), reversed(forward), strict=True):
        earlier = {}
        for key, rest in suffix.items():
            for prev, labels in arcs[key]:
                merge(earlier, prev, rest | labels)
                if labels:
                    all_hits = before[prev] | rest | labels
                    for dest in labels:
                        merge(through, dest, all_hits)
        suffix = earlier
    assert suffix[0] == must
    assert all(j in forced and must <= forced for j, forced in through.items())
    return must, through


def profiles(problem, prices, logical=True):
    """Enumerate only undominated row offers. Other columns then decouple."""
    h = len(problem.rows)
    assert h <= 12
    assert len(prices) == len(problem.batches)
    assert all(type(p) is int and p >= 0 for p in prices)
    prefix = list(accumulate(prices, initial=0))
    penalties = {
        j: 8 * (j in problem.taxed)
        + prefix[problem.items[j][0]]
        - prefix[problem.items[problem.before[j]][0]]
        for j in problem.before
    }
    for flags in product([0, 1], repeat=h):
        paid = {k for k, a in zip(problem.rows, flags) if a}
        value = 8 * len(paid) * (problem.w + 1) - problem.slots * sum(prices)
        forced, implications_on = set(), {}
        for group in problem.cohorts:
            c, dag = decisions(problem, group, penalties, paid)
            value += c
            if logical:
                must, when = implications(dag)
                forced.update(must)
                implications_on.update(when)
        yield value, forced, implications_on
