"""Upper bounds from mandatory pattern witnesses of independently measured results."""
from dataclasses import dataclass
from math import isqrt

from . import embedding, grammar, transfer
from audit_pack import require


@dataclass(frozen=True)
class Witness:
    source: str
    arm: int
    terms: tuple


@dataclass(frozen=True)
class Bound:
    size: int
    degree: int
    witnesses: tuple


class Projected:
    """Keep the complete target facts but require coverage only on selected variables."""

    def __init__(self, facts, columns):
        require(columns <= facts.names, "projection outside target")
        self.names = columns
        self.candidates = facts.candidates


def eligible(clause):
    return clause.source and transfer.safe_path_source(clause)


def mask(names, columns):
    return sum(1 << i for i, symbol in enumerate(names) if symbol in columns)


def columns(facts, terms):
    return facts.names.intersection(x for _, x in terms)


def mandatory(branch):
    # Any one mandatory witness has an extension through every trailing left join.
    return grammar.Clause(branch.required)


def verify(branch, target, inputs, sizes, certificate):
    """Replay without using the optimizer or inferring any answer from a failed plan."""
    require(eligible(branch), "unsupported branch")
    require(type(certificate.degree) is int and certificate.degree in (1, 2), "invalid cover depth")
    facts = embedding.Facts(branch)
    counts = {v: 0 for v in branch.names}
    product = 1
    for item in certificate.witnesses:
        key, index = item.source, item.arm
        require(key in sizes and key != target and type(index) is int and 0 <= index < len(inputs[key]),
                "unproved or circular input")
        clause = mandatory(inputs[key][index])
        require(eligible(clause), "unsupported anchor")
        covered = columns(facts, item.terms)
        embedding.verify(clause, Projected(facts, covered), embedding.Embedding(item.terms, ()))
        n = sizes[key]
        require(type(n) is int and n >= 0, "invalid cardinality")
        product *= n
        for term in covered:
            counts[term] += 1
    require(not product or all(v >= certificate.degree for v in counts.values()), "incomplete cover")
    result = product if certificate.degree == 1 else isqrt(product)
    require(type(certificate.size) is int and certificate.size == result, "wrong bound")
    return result


def minimize(width, choices, degree):
    """Complete a one- or two-fold cover using exact products and integer roots."""
    require(type(width) is int and 0 <= width <= 12 and type(degree) is int and degree in (1, 2), "unsupported cover")
    full = (1 << width) - 1
    # One best certificate for each subset. A larger projection at no greater
    # cost can replace a smaller one, including when the same source repeats.
    queue = []
    for bits, (size, proof) in sorted(choices.items(), key=lambda x: (x[1][0], -x[0].bit_count(), x[0])):
        require(type(size) is int and size >= 0 and type(bits) is int and 0 <= bits <= full, "invalid choice")
        if size == 0:
            return Bound(0, degree, (proof,))
        if bits and not any(bits & ~other == 0 for other, _, _ in queue):
            queue.append((bits, size, proof))
    if any(not any(bits >> i & 1 for bits, _, _ in queue) for i in range(width)):
        return None
    best = {(0, 0): (1, ())}
    for bits, size, proof in queue:
        for (once, twice), (cost, used) in list(best.items()):
            for _ in range(degree):
                nxt = (once | bits, (twice | (once & bits)) if degree == 2 else 0)
                if nxt == (once, twice):
                    break
                once, twice = nxt
                used += (proof,)
                cost *= size
                if nxt not in best or cost < best[nxt][0]:
                    best[nxt] = cost, used
    product, uses = best[full, full if degree == 2 else 0]
    return Bound(product if degree == 1 else isqrt(product), degree, uses)


class Index:
    def __init__(self, inputs, sizes):
        self.inputs = inputs
        self.sizes = sizes
        self.sources = []
        for name, size in sorted(sizes.items()):
            require(type(size) is int and size >= 0, "invalid anchor")
            for index, arm in enumerate(inputs[name]):
                clause = mandatory(arm)
                if eligible(clause):
                    self.sources.append((name, index, clause))

    def offers(self, target, branch):
        require(eligible(branch), "unsupported target")
        facts = embedding.Facts(branch)
        names = sorted(facts.names)
        projection = Projected(facts, frozenset())
        choices = {}
        for key, index, clause in self.sources:
            if key == target:
                continue
            n = self.sizes[key]
            for proof in embedding.match(clause, projection, optional=False):
                covered = columns(facts, proof.terms)
                bits = mask(names, covered)
                if bits in choices and choices[bits][0] <= n:
                    continue
                choices[bits] = (n, Witness(key, index, proof.terms))
                if not n:
                    return choices
        return choices

    def solve(self, target, branches):
        if any(not eligible(b) or len(b.names) > 12 for b in branches):
            return None
        result = []
        for branch in branches:
            choices = self.offers(target, branch)
            covers = tuple(minimize(len(branch.names), choices, degree) for degree in (1, 2))
            if covers[0] is None:
                require(covers[1] is None, "inconsistent feasibility")
                return None
            for cover in covers:
                verify(branch, target, self.inputs, self.sizes, cover)
            require(covers[1].size <= covers[0].size, "double cover weakened a bound")
            result.append(covers)
        return tuple(sum(pair[i].size for pair in result) for i in range(2)), result
