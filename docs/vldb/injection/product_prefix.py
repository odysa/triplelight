"""Acquire all universally necessary labels before choosing optional paid work."""
from collections import Counter
from dataclasses import dataclass

from . import product_mandatory as mandatory, product_probes as probes
from .factor_span import require


def star_forest(catalog):
    """Exact hidden-price solvability at width two without prior answers."""
    supports = {k: frozenset(row) for k, row in catalog.items()}
    require(all(0 < len(s) <= 2 for s in supports.values()), "different product width")
    if len(set(supports.values())) < len(supports):
        return False
    incident = Counter(v for row in supports.values() for v in row)
    return all(len(row) == 1 or any(incident[v] == 1 for v in row) for row in supports.values())


@dataclass(frozen=True)
class Outcome:
    purchased: dict
    unavailable: tuple
    inferred: dict
    unresolved: tuple
    rounds: tuple


def prefix(rows, prior, read, *, reverse=False, cap=100_000):
    """The optional callback sees one chosen label at a time. None denotes an unavailable answer."""
    observed = prior.copy()
    active = rows.copy()
    rounds, unavailable = [], []
    purchased, inferred = {}, {}
    while active.keys() != observed.keys():
        state = mandatory.classify(active, observed, cap=cap)
        counts = dict(state.stats, mandatory=len(state.necessary), implied=len(state.implied),
                      optional=len(state.optional), opt_positive=len(state.omittable_positive),
                      opt_zero=len(state.omittable_zero))
        if state.implied:
            scope = {k: rows[k] for k in sorted(observed.keys() | state.implied)}
            reconstructed = probes.recover(scope, observed)
            for key in sorted(state.implied):
                inferred[key] = reconstructed[key]
                del active[key]
        if not state.necessary:
            rounds.append(counts)
            break
        bought = 0
        for key in sorted(state.necessary, reverse=reverse):
            value = read(key)
            if value is None:
                unavailable.append(key)
                del active[key]
            else:
                require(type(value) is int and value >= 0, "bad purchase")
                purchased[key] = observed[key] = value
                bought += 1
        rounds.append(dict(counts, purchased=bought, unavailable=len(state.necessary) - bought))
    unresolved = tuple(sorted(active.keys() - observed.keys()))
    require(len(rows) == len(observed) + len(inferred) + len(unavailable) + len(unresolved), "lost label")
    return Outcome(purchased, tuple(unavailable), inferred, unresolved, tuple(rounds))
