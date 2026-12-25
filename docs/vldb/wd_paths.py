"""Inspect WDBench path syntax before the SPARQL parser splits sequences into joins."""

from .anchors import scope
from .cardinality import volume_plan
from .injection import grammar
from audit_pack import require


def shape(tokens):
    """Preserve the operator tree and repeated labels, scoped to one path."""
    # The witness parser erases negated IRIs. Give this sole grammar form
    # its own label before parsing, so !p and !q remain distinguishable.
    labels = {}
    for token in tokens:
        if grammar.IRI.fullmatch(token):
            labels.setdefault(token, chr(ord("p") + len(labels)))
    negated = iter(labels[tokens[i + 1]] for i, t in enumerate(tokens) if t == b"!")

    def render(tree, minimum=0):
        kind = tree[0]
        if kind == "label":
            return labels[tree[1]]
        if kind == "unknown":
            return "!" + next(negated)
        if kind in ("either", "sequence"):
            op, rank = ("|", 1) if kind == "either" else ("/", 2)
            text = render(tree[1], rank) + op + render(tree[2], rank + 1)
        elif kind == "inverse":
            rank = 3
            text = "^" + render(tree[1], 4)
        else:
            rank = 4
            text = render(tree[1], 5) + {"maybe": "?", "star": "*", "plus": "+"}[kind]
        return f"({text})" if rank < minimum else text

    return render(grammar.syntax(tokens))


def factorization(edges, left, right):
    """Can the preceding mandatory joins supply a product of endpoint bindings?"""

    def separate(excluded=None):
        seen = {left}
        while True:
            before = len(seen)
            for names in edges:
                if names & seen:
                    seen.update(names - {excluded})
            if len(seen) == before:
                return right not in seen

    if separate():
        return "independent"
    pivots = set().union(*edges) - {left, right}
    return "by_key" if any(separate(key) for key in pivots) else "coupled"


def sites(case):
    prefix = b"SELECT * WHERE { "
    require(case.query.startswith(prefix) and case.query.endswith(b" }"), "unexpected wrapper")
    atoms = grammar.path_tokens(case.query[len(prefix) : -2])
    edges, bound = [], set()
    anchor = isinstance(scope.inspect(case), scope.Shape)

    def endpoint(term):
        if not grammar.variable(term):
            return "fixed"
        return "bound" if term in bound else "new"

    for index, (left, tokens, right) in enumerate(atoms, 1):
        if len(tokens) > 1:
            a, b = endpoint(left), endpoint(right)
            demand = ("unbound", "single_bound", "dual_bound")[int(a != "new") + int(b != "new")]
            product = "-"
            if left == right:
                demand = "diagonal"
            elif a == b == "bound":
                product = factorization(edges, left, right)
            yield dict(
                case=case.key,
                atom=index,
                shape=shape(tokens),
                subject=a,
                object=b,
                demand=demand,
                prefix_product=product,
                anchor_product=int(anchor),
            )
        # Property labels are constants in the path grammar. A direct triple
        # can additionally bind a predicate variable.
        names = {v for v in (left, right, *tokens) if grammar.VARIABLE.fullmatch(v)}
        bound.update(names)
        edges.append(names)


def census(source):
    return [row for case in volume_plan.selected(source).values() for row in sites(case)]
