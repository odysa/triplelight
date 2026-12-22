"""Replay short product identities using measured sizes only, without row elimination."""
from collections import Counter, defaultdict
from itertools import combinations_with_replacement

from . import bounds, factor_forms, projection_report
from ..cardinality import volume_checked
from ..cardinality.capture import canonical
from audit_pack import require
from prepare import digest


def multiply(first, second):
    result = Counter()
    for a, n in first.items():
        for b, m in second.items():
            result[tuple(sorted(a + b))] += n * m
    return result


def support(product):
    return {i for term in product for i in term}


def shift(product, target):
    """Propose one monomial by subtraction. Recheck the complete identity."""
    if not target or len(product) != len(target):
        return None

    def by_degree(t):
        return len(t), t

    quotient = Counter(min(product, key=by_degree)) - Counter(min(target, key=by_degree))
    candidate = tuple(sorted(quotient.elements()))
    if multiply(target, {candidate: 1}) == product:
        return candidate


def short_proofs(forms, observed):
    holders = defaultdict(set)
    divisors = {(): None}
    for key, row in sorted(forms.items()):
        if not observed.get(key):
            continue
        for symbol in support(row):
            holders[symbol].add(key)
        if len(row) == 1 and next(iter(row.values())) == 1:
            divisors.setdefault(next(iter(row)), key)
    for key, target in sorted(forms.items()):
        if key in observed or not any(len(k) > 1 for k in target):
            continue
        choices = sorted(set().union(*(holders[x] for x in support(target))))
        options = []
        for a, b in combinations_with_replacement(choices, 2):
            delta = shift(multiply(forms[a], forms[b]), target)
            if delta in divisors:
                options.append((len(delta), a, b, divisors[delta]))
                if not delta:
                    break
        if options:
            _, a, b, divisor = min(options)
            yield key, (a, b, divisor)


def verify(forms, observed, key, proof):
    """Multiply out by Cartesian enumeration of labeled alternative occurrences."""
    left, right, denominator = proof
    require(key not in observed and all(item in observed for item in (left, right)), "not independently observed")
    divisor = 1 if denominator is None else observed[denominator]
    require(divisor > 0, "cancellation by zero")

    def expand(first, second):
        result = Counter()
        for a in Counter(forms[first]).elements():
            others = Counter(forms[second]).elements() if second is not None else [()]
            for b in others:
                result[frozenset(Counter(a + b).items())] += 1
        return result

    require(expand(left, right) == expand(key, denominator), "inequivalent tagged products")
    result, remainder = divmod(observed[left] * observed[right], divisor)
    require(not remainder, "nonintegral length")
    return result


def measured():
    earlier = projection_report.evidence()[0]["diagnostic"]
    known = dict(earlier)
    for key, n in volume_checked.counts(include_repeat=True, include_secondary=True).items():
        require(known.setdefault(key, n) == n, "conflicting independent sources")
    return known


def checks(source):
    forms = factor_forms.compile_all(bounds.corpus(source)[0], simplify=False)[0]
    return prove(forms, measured())


def prove(forms, observed):
    sizes, details = {}, {}
    for key, proof in short_proofs(forms, observed):
        size = verify(forms, observed, key, proof)
        sizes[key] = size
        details[digest(canonical(key))] = dict(terms=len(forms[key]),
                                              inputs=[observed[k] if k is not None else 1 for k in proof],
                                              proof_sha256=digest(canonical(proof)), size=size)
    return sizes, details


def separate(sizes, projections):
    require(all(k not in projections or n == projections[k] for k, n in sizes.items()),
            "conflict with projection equality")
    return {k: n for k, n in sizes.items() if k not in projections}


def counts(source):
    """Return only identities beyond the previous symbolic and numerical stages."""
    from . import projection_comparison

    sizes, _ = checks(source)
    earlier = projection_comparison.counts(source)
    extra = separate(sizes, earlier)
    require(digest(canonical(extra)) == "fa3b1c55330b9047873fc07e33f884ba2c618fc36ab3ae08a96d9976f23d0bd9",
            "different independent product additions")
    return extra
