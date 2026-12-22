"""Compile positive full-bag branches into sums of disjoint component products."""
from collections import Counter, defaultdict
from itertools import permutations, product
from math import factorial, prod

from . import embedding, grammar, upper
from audit_pack import require

ACTIVE = (("identity",),)


def atom(arc, assignment):
    def term(node):
        return (1, assignment[node]) if grammar.variable(node) else (0, node.hex())

    left, right = term(arc.left), term(arc.right)
    choices = tuple(sorted({(term(label), inverse) for label, inverse in arc.links}))
    forward = (arc.kind, left, choices, right)
    if arc.kind == "edge":
        require(len(choices) == 1 and not choices[0][1], "unexpected direct route")
        return forward
    require(arc.kind in ("star", "plus", "maybe") and choices, "unrecognized path")
    backward = (arc.kind, right, tuple(sorted((link, not flag) for link, flag in choices)), left)
    return min(forward, backward)


def identify(component):
    """Equal keys exhibit an actual variable renaming. A cutoff may miss equivalent forms."""
    if len(component.required) == 1:
        edge, = component.required
        if edge.nullable and edge.left == edge.right:
            return ACTIVE if grammar.variable(edge.left) else None
    names = sorted(component.names)

    def code(assignment):
        return tuple(sorted({atom(arc, assignment) for arc in component.required}))

    # Colors only narrow the set of permutations. Every final serialization
    # includes all roles of every variable and uses an injective assignment.
    colors = defaultdict(list)
    for special in names:
        colors[code({v: int(v == special) for v in names})].append(special)
    groups = [colors[key] for key in sorted(colors)]
    if prod(factorial(len(group)) for group in groups) > 4096:
        return code({v: i for i, v in enumerate(names)})
    return min(code({v: i for i, v in enumerate(sum(order, ()))})
               for order in product(*(permutations(group) for group in groups)))


def reduce_clause(clause):
    """Only delete an atom already true on every assignment of the others."""
    pending = list(clause.required)
    for atom in clause.required:
        rest = list(pending)
        rest.remove(atom)
        other = grammar.Clause(tuple(rest))
        if other.names != clause.names or not upper.eligible(other):
            continue
        pattern, allowed = embedding.Facts(other).candidates(atom)
        if pattern in allowed:
            pending = rest
    return grammar.Clause(tuple(pending))


def polynomial(branches, *, simplify=True):
    if not branches or any(not upper.eligible(c) for c in branches):
        return None
    result = Counter()
    for branch in branches:
        parts = embedding.components(reduce_clause(branch) if simplify else branch)
        term = tuple(sorted(item for c in parts if (item := identify(c)) is not None))
        result[term] += 1
    return result


def compile_all(corpus, *, simplify=True):
    forms = {k: p for k, branches in corpus.items() if (p := polynomial(branches, simplify=simplify)) is not None}
    shapes = sorted({factor for row in forms.values() for term in row for factor in term})
    slots = {factor: i for i, factor in enumerate(shapes)}
    return {k: {tuple(slots[var] for var in term): weight for term, weight in row.items()}
            for k, row in forms.items()}, shapes
