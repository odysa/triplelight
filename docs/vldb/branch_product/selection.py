"""Admit the two multi-branch targets, four prior controls and every further one-edge forward assignment."""

from dataclasses import dataclass

from ..wildcard import model, chain_receipts
from . import assignments, coefficients
from factor_diagnostic import encoded
from factor_scope import digest, parse, require


@dataclass(frozen=True)
class Check:
    key: str
    query: bytes
    branches: int
    leaves: int
    predicates: tuple
    stage: str


def shape(item, source):
    if len(source.mandatory) != 1 or any(len(s) != 1 for _, s in source.chains):
        return None
    first, = source.mandatory
    root, p, o = first
    if not model.variable(o) and not o.startswith(b"<"):
        return None
    _, groups = parse(item.query)
    seen = {root, o}
    links, tails = {}, {}
    for (t,), nested in groups:
        s, rel, obj = t
        if nested or not model.variable(s) or not model.variable(obj) or s not in seen or obj in seen:
            return None
        seen.add(obj)
        if s == root:
            links[obj] = rel
        elif s in links and s not in tails:
            tails[s] = rel
        else:
            return None
    require(len(tails) == len(source.chains) and len(links) - len(tails) == len(source.private))
    # Match Java's local posting order even when two syntactic roles share one predicate.
    return tuple(dict.fromkeys([p, *(links[t] for t in links if t not in tails),
                                 *(links[t] for t in links if t in tails), *(tails[t] for t in links if t in tails)]))


def roster(checkout, hdt):
    groups = assignments.jobs(checkout)
    signed, refs = chain_receipts.references(checkout, [j for g in groups.values() for j in g], hdt)
    tails = coefficients.totals(checkout, hdt, signed["projection"])
    candidates = {"multiple": [], "controls": [], "further": []}
    for item, source in model.cases(checkout):
        if source is None or (pattern := shape(item, source)) is None:
            continue
        size = refs[item.key]
        stage = ("multiple" if len(source.chains) > 1 else "controls" if size.lower == size.upper else "further")
        candidates[stage].append(Check(item.key, item.query, len(source.chains), len(source.private), pattern, stage))
    require([len(rows) for rows in candidates.values()] == [2, 4, 31])
    ordered = [job for rows in candidates.values() for job in rows]
    require(len({j.key for j in ordered}) == len({j.query for j in ordered}) == 37)
    require([j.key for j in candidates["multiple"]] == [j.key for j in groups["multiple"]])
    return ordered, signed, refs, tails


def payload(jobs):
    require(all(b"\n" not in j.query and b"\r" not in j.query for j in jobs))
    return b"".join(j.query + b"\n" for j in jobs)


def summary(jobs, signed, refs, tails):
    terms = {}
    records = [(j.stage, j.key, j.branches, j.leaves, [terms.setdefault(p, len(terms)) for p in j.predicates])
               for j in jobs]
    controls = [[j.key, refs[j.key].lower] for j in jobs if j.stage == "controls"]
    full = [j for j in jobs if j.stage == "multiple"]
    coverage = [dict(branches=j.branches, lower_bits=refs[j.key].lower.bit_length(),
                     upper_bits=refs[j.key].upper.bit_length()) for j in full]
    return dict(questions=len(jobs), order=digest(encoded(records)), sequence=digest(payload(jobs)),
                predicates=len(terms), phases=[["multiple", 2], ["controls", 4], ["further", 31]],
                controls=digest(encoded(controls)), identities=signed, coverage=coverage,
                totals=digest(encoded([[j.key, tails[j.key]] for j in jobs])))
