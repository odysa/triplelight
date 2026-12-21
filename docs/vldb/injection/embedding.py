"""Witness-preserving embeddings. A refusal here supplies no cardinality information."""
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache

from .grammar import variable
from audit_pack import require


def connect(pairs):
    """Close symbolic endpoints under concatenation, retaining only witnessed self-loops."""
    links = defaultdict(set)
    for start, end in pairs:
        links[start].add(end)
    for start in sorted(links):
        pending = list(links[start])
        while pending:
            node = pending.pop()
            for end in links.get(node, ()):
                if end not in links[start]:
                    links[start].add(end)
                    pending.append(end)
    return {(start, end) for start in links for end in links[start]}


class Facts:
    """Terms are syntactic. Two distinct variables need not have distinct values."""

    def __init__(self, clause, active=()):
        require(clause.source, "unsupported source")
        self.arcs = clause.required
        self.names = clause.names | {x for x in active if variable(x)}
        self.edges = frozenset(a.edge for a in self.arcs if a.edge)
        self.active = set(active)
        for arc in self.arcs:
            if arc.kind in ("edge", "plus") or (variable(arc.left) and variable(arc.right)):
                self.active.update((arc.left, arc.right))

    @lru_cache(maxsize=8192)
    def route(self, kind, choices, fixed):
        """The support of every certified source atom is included in the requested relation."""
        allowed = {
            "star": {"edge", "plus", "star", "maybe"},
            "plus": {"edge", "plus"},
            "maybe": {"edge", "maybe"},
            "identity": set(),
            "unknown": set(),
        }[kind]
        pairs = set()
        for arc in self.arcs:
            if arc.kind not in allowed:
                continue
            if arc.nullable and not fixed and not {arc.left, arc.right} <= self.active:
                continue
            if all(step in choices for step in arc.links):
                pairs.add((arc.left, arc.right))
            if all((label, not reverse) in choices for label, reverse in arc.links):
                pairs.add((arc.right, arc.left))
        if len(pairs) > 1 and kind in ("star", "plus"):
            pairs = connect(pairs)
        if kind in ("star", "maybe", "identity"):
            pairs.update((x, x) for x in self.active)
        return tuple(sorted(pairs))

    def candidates(self, arc):
        if arc.edge:
            return arc.edge, sorted(self.edges)
        endpoints = arc.left, arc.right
        fixed = [t for t in endpoints if not variable(t)]
        tuples = self.route(arc.kind, arc.links, bool(fixed))
        if fixed and arc.nullable:
            # Literal query constants in the endpoint positions explicitly allow identity.
            tuples += ((fixed[0], fixed[0]),)
        return endpoints, tuples


@dataclass(frozen=True)
class Embedding:
    terms: tuple
    selected: tuple


def unify(names, values):
    bindings = {}
    for name, term in zip(names, values, strict=True):
        if variable(name):
            if bindings.setdefault(name, term) != term:
                return None
        elif name != term:
            return None
    return tuple(sorted(bindings.items()))


def selected_atoms(branch, selected):
    """Every selected child is evaluated independently of its enclosing left row."""
    used, atoms = [], []

    def local(group, path, outside):
        atoms.extend(group.required)
        bound = set(group.required_names)
        blocked = set()
        for i, child in enumerate(group.optional):
            address = path + (i,)
            if address not in selected:
                blocked.update(child.names - bound)
                continue
            used.append(address)
            context = outside | group.required_names
            for j, other in enumerate(group.optional):
                if j != i:
                    context = context | other.names
            extension = local(child, address, context)
            if extension is None or extension & blocked:
                return None
            bound.update(extension)
        # A nested omitted arm may force a conflicting binding to a parent's
        # variable. A merely global left-to-right scan misses this case.
        if not group.names.intersection(outside) <= bound:
            return None
        return bound

    proved = local(branch, (), frozenset())
    return tuple(atoms) if proved is not None and selected == tuple(used) else None


def match(branch, facts, optional, fixed=frozenset()):
    """For each selected atom, keep a globally consistent map into source terms."""
    cache = {}

    def choices(arc):
        if arc not in cache:
            names, alternatives = facts.candidates(arc)
            cache[arc] = tuple(sorted({
                rule for row in alternatives
                if (rule := unify(names, row)) is not None
                and not any(k in fixed and variable(v) for k, v in rule)
            }))
        return cache[arc]

    def assignments(rules, bindings):
        if not rules:
            yield bindings
            return
        for candidate in rules[0]:
            if all(bindings.get(k, v) == v for k, v in candidate):
                yield from assignments(rules[1:], bindings | dict(candidate))

    def visit(group, path, terms, skipped, selected):
        if group.required_names & skipped:
            return
        rules = sorted((choices(arc) for arc in group.required), key=len)
        for extension in assignments(rules, terms):
            yield from tails(group.optional if optional else (), path, 0, extension, skipped, selected)

    def tails(children, path, i, terms, skipped, selected):
        if i == len(children):
            yield terms, skipped, selected
            return
        child = children[i]
        here = path + (i,)
        # Selecting an entire BGP is safe only if an earlier omitted group cannot bind
        # one of its fresh variables. Left joins may share variables across group boundaries.
        for ext, blocked, used in visit(child, here, terms, skipped, selected + (here,)):
            yield from tails(children, path, i + 1, ext, blocked, used)
        barrier = skipped | (child.names - terms.keys())
        yield from tails(children, path, i + 1, terms, barrier, selected)

    if len(facts.names) > len((branch.names if optional else branch.required_names) - fixed):
        return
    for terms, _, selected in visit(branch, (), {}, frozenset(), ()):
        if facts.names.issubset(terms.values()) and selected_atoms(branch, selected) is not None:
            yield Embedding(tuple(sorted(terms.items())), selected)


def verify(branch, facts, proof):
    """Replay a single certificate without searching, including every skip dependency."""
    terms = dict(proof.terms)
    require(proof.terms == tuple(sorted(terms.items())), "duplicate or unsorted variables")
    selected = selected_atoms(branch, proof.selected)
    require(selected is not None, "unsafe OPTIONAL selection")
    bound = set()
    for arc in selected:
        bound.update(arc.names)
        pattern, choices = facts.candidates(arc)
        require(all(k in terms for k in arc.names), "unbound target witness")
        require(tuple(terms[t] if variable(t) else t for t in pattern) in choices, "unproved atom")
    require(bound == terms.keys(), "unmatched witness")
    require(facts.names <= set(terms.values()), "lost witness variable")


def components(group):
    """Independent mandatory factors. Optional groups stay outside this product."""
    from .grammar import Clause
    remaining = list(group.required)
    while remaining:
        todo = [remaining.pop()]
        result = []
        while todo:
            arc = todo.pop()
            result.append(arc)
            todo.extend(x for x in remaining if arc.names & x.names)
            remaining = [x for x in remaining if not arc.names & x.names]
        yield Clause(tuple(result))
