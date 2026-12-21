"""Compose verified injections by branch sums, independent components and disjoint term cells."""
from collections import defaultdict
from dataclasses import dataclass
from math import prod

from .embedding import Facts, components, match, verify
from .grammar import Clause, edge, variable
from audit_pack import require


@dataclass(frozen=True)
class Bound:
    lower: int
    method: str
    sources: tuple = ()

    @property
    def labels(self):
        if self.method == "witness":
            return [self.sources[0]]
        return [name for child in self.sources for name in child.labels]


NONE = Bound(0, "none")
ACTIVE = frozenset(("@subject", "@triples", "@unit"))


def best(*values):
    return max(values, key=lambda x: x.lower)


def plus(bounds, label):
    positive = tuple(x for x in bounds if x.lower)
    if len(positive) < 2:
        return positive[0] if positive else NONE
    return Bound(sum(x.lower for x in positive), label, positive)


def all_of(bounds):
    values = tuple(bounds)
    if not values or not all(x.lower for x in values):
        return NONE
    if len(values) == 1:
        return values[0]
    return Bound(prod(x.lower for x in values), "product", values)


def distinct(witnesses):
    """Use one partition at a time. Different keys of the same variable are disjoint."""
    cells = defaultdict(dict)
    answer = NONE
    for proof in witnesses:
        answer = best(answer, proof)
        for key, value in proof.sources[1].terms:
            if not variable(value):
                cells[key][value] = best(cells[key].get(value, NONE), proof)
    for choices in cells.values():
        answer = best(answer, plus(choices.values(), "disjoint"))
    return answer


def safe_path_source(clause):
    """Do not rely on bound-variable identity quirks in a path-size anchor.

    An endpoint reused by a nullable operator with two variables must either
    be known active, or occur only in those both-variable nullable paths.
    """
    guaranteed = set()
    unsafe = set()
    free = set()
    for atom in clause.required:
        if atom.kind in ("edge", "plus"):
            guaranteed.update((atom.left, atom.right))
        if atom.edge and variable(atom.edge[1]):
            unsafe.add(atom.edge[1])
        if atom.nullable:
            if variable(atom.left) and variable(atom.right):
                free.update((atom.left, atom.right))
            else:
                unsafe.update((atom.left, atom.right))
    return not (free & unsafe - guaranteed)


class Index:
    def __init__(self, inputs, numbers, graph):
        self.facts = {}
        self.rows = {}
        self.role = defaultdict(set)
        self.path_sources = set()
        self.direct_sources = set()
        if graph["expected_subjects"]:
            self._insert("@subject", Facts(Clause(()), [b"?a"]), graph["expected_subjects"])
        if graph["expected_triples"]:
            self._insert("@triples", Facts(Clause((edge(b"?a", b"?p", b"?b"),))), graph["expected_triples"])
        self._insert("@unit", Facts(Clause(())), 1)
        for key, branches in inputs.items():
            if key not in numbers or not numbers[key] or len(branches) != 1:
                continue
            [clause] = branches
            if not clause.source or not safe_path_source(clause):
                continue
            self._insert(key, Facts(clause), numbers[key])
            if key.startswith(("paths/", "c2rpqs/")):
                self.path_sources.add(key)
            else:
                self.direct_sources.add(key)

    def _insert(self, key, facts, size):
        require(key not in self.facts and type(size) is int and size > 0, "invalid source")
        self.facts[key] = facts
        self.rows[key] = size
        for triple in facts.edges:
            for i, term in enumerate(triple):
                if not variable(term):
                    self.role[i, term].add(key)

    def candidates(self, branch):
        filters = []
        for atom in branch.required:
            if atom.edge:
                filters.extend(self.role[i, term] for i, term in enumerate(atom.edge) if not variable(term))
        if not filters:
            return self.facts.keys()
        filters.sort(key=len)
        return set.intersection(*filters)

    def witnesses(self, branch, target, optional):
        """A tie is resolved by label then by the deterministic binding search."""
        for source in sorted(self.candidates(branch)):
            if source == target:
                continue
            facts = self.facts[source]
            proof = next(match(branch, facts, optional=False), None)
            if proof is None and optional and branch.optional:
                proof = next(match(branch, facts, optional=True), None)
            if proof is not None:
                verify(branch, facts, proof)
                yield Bound(self.rows[source], "witness", (source, proof))

    def solve(self, target, branch):
        witnesses = list(self.witnesses(branch, target, optional=True))
        primary = [w for w in witnesses if not w.sources[1].selected]
        elementary = [w for w in primary if w.sources[0] not in self.path_sources]
        graph = [w for w in elementary if w.sources[0] in ACTIVE]
        single = best(NONE, *witnesses)
        partition = distinct(witnesses)
        parts = list(components(branch))
        product, combined = single, partition
        if len(parts) > 1:
            partial = [list(self.witnesses(factor, target, optional=False)) for factor in parts]
            product = best(single, all_of(best(NONE, *group) for group in partial))
            combined = best(partition, all_of(distinct(group) for group in partial))
        return dict(domain=best(NONE, *graph), direct=best(NONE, *elementary), paths=best(NONE, *primary),
                    optional=single, product=product, partition=partition, combined=combined)

    def derive(self, target, branches):
        rows = [self.solve(target, branch) for branch in branches]
        return {label: plus([row[label] for row in rows], "alternative") for label in rows[0]}
