"""Predict correction probes from generated relations without using a native query plan."""
from collections import Counter

from .chain_fixture import blocks
from factor_scope import require


def race(prices, inverse):
    """All race prices attainable by permutation of indivisible forward root blocks."""
    direct = sum(prices)
    if not inverse:
        require(not direct)
        return {0}
    if inverse > direct:
        return {2 * direct}
    # For a prospective closing block find every subset price below
    # the reverse budget that reaches it when the closing block is added.
    costs = set()
    for closing in set(prices):
        if not closing:
            continue
        others = list(prices)
        others.remove(closing)
        subset = 1
        for value in others:
            subset |= subset << value
        costs.update(inverse + i for i in range(max(0, inverse - closing), inverse) if subset & (1 << i))
    require(costs)
    return costs


def predict(roots, edges, continuations):
    """One fixed required key, no other root guards and no private multiplicity."""
    roots, edges, continuations = set(roots), set(edges), set(continuations)
    link = Counter(x for x, _ in edges)
    owners = Counter(y for y, _ in continuations)
    heavy = {k for k, n in owners.items() if n > 1}
    active = [link[x] for x in roots if link[x]]
    enabled = bool(active) and len(continuations) > 1
    direct = [2 * n for n in active] if enabled else []
    parents = sum(y in heavy for _, y in edges)
    inverse = 2 * len(owners) + len(heavy) + 2 * parents if enabled else 0
    qualified = sum(y in heavy and x in roots for x, y in edges)
    possible = sorted(race(direct, inverse))
    # An empty mandatory list returns before the tail lookup.
    return dict(live=len(roots), missing=len(roots) - len(active), edges=sum(active),
                tail=len(continuations) if roots else 0, qualified=qualified if enabled else 0,
                owners=len(owners) if enabled else 0, heavy=len(heavy) if enabled else 0,
                parents=parents if enabled else 0, forward=sum(direct), reverse=inverse, race=possible)


def predict_blocks():
    return {name: predict(*parts) for name, *parts in blocks()}


def verify(attempts):
    lookup = {(a["case"], a["mode"]): a["work"] for a in attempts}
    require(len(lookup) == len(attempts))
    report = predict_blocks()
    primary = ("chain", "chain-reverse", "chain-race")
    for key, p in report.items():
        front, back, mixed = [lookup[key, mode] for mode in primary]
        for row in (front, back, mixed):
            require(all(row[k] == p[k] for k in ("live", "missing", "edges", "tail")))
        require(all(back[k] == p[k] for k in ("owners", "heavy", "parents", "qualified", "reverse")))
        require(front["forward"] == p["forward"])
        require(mixed["reverse"] + mixed["forward"] in p["race"])
    return report


if __name__ == "__main__":
    import argparse
    from pathlib import Path
    from factor_diagnostic import write

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    write(parser.parse_args().output, predict_blocks())
