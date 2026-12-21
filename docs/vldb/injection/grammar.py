"""A strict reader for the five frozen SELECT-* files and their positive branch witnesses."""
from dataclasses import dataclass
from functools import cached_property
from itertools import product
import re

from ..cardinality.capture import ORDER
from audit_pack import require
from factor_scope import parse, pinned
from paired_scope import PATH_TOKEN

VARIABLE = re.compile(rb"\?x[0-9]+")
IRI = re.compile(rb"<[A-Za-z][A-Za-z0-9+.-]*:[^<>\\\s]*>")


def variable(term):
    return term.startswith(b"?")


def legal(term):
    require(VARIABLE.fullmatch(term) or IRI.fullmatch(term), "unexpected RDF term")
    return term


@dataclass(frozen=True)
class Arc:
    left: bytes
    right: bytes
    kind: str
    links: tuple = ()

    @property
    def edge(self):
        if self.kind == "edge":
            return self.left, self.links[0][0], self.right

    @cached_property
    def names(self):
        return frozenset(v for v in (self.edge or (self.left, self.right)) if variable(v))

    @property
    def nullable(self):
        return self.kind in ("star", "maybe", "identity")


def edge(left, label, right):
    return Arc(left, right, "edge", ((label, False),))


@dataclass(frozen=True)
class Clause:
    required: tuple
    optional: tuple = ()

    @cached_property
    def names(self):
        return frozenset().union(*(a.names for a in self.required), *(c.names for c in self.optional))

    @cached_property
    def required_names(self):
        return frozenset().union(*(a.names for a in self.required))

    @property
    def source(self):
        return not self.optional and all(a.kind not in ("identity", "unknown") for a in self.required)


def direct(atoms, children):
    return Clause(tuple(edge(*map(legal, atom)) for atom in atoms),
                  tuple(direct(*child) for child in children))


def exposed(group, outside=frozenset()):
    """Report one flag for each optional child, with all crossing names in scope."""
    for i, child in enumerate(group.optional):
        context = outside | group.required_names
        for j, other in enumerate(group.optional):
            if j != i:
                context = context | other.names
        yield bool((child.names & context) - child.required_names)
        yield from exposed(child, context)


def path_tokens(raw):
    groups = []
    arm = []
    pos = 0
    body = raw.strip()
    while pos < len(body):
        match = PATH_TOKEN.match(body, pos)
        require(match is not None, "unexpected path token")
        pos = match.end()
        token = match[1]
        if token != b".":
            arm.append(token)
            if pos < len(body):
                continue
        require(len(arm) >= 3, "short path")
        groups.append((legal(arm[0]), arm[1:-1], legal(arm[-1])))
        arm = []
    return groups


def syntax(tokens):
    """The input is a single SPARQL 1.1 path, already split at atom boundaries."""
    cursor = iter([*tokens, None])
    token = next(cursor)

    def take():
        nonlocal token
        require(token is not None, "truncated path")
        value = token
        token = next(cursor)
        return value

    def unit():
        inverse = token == b"^"
        if inverse:
            take()
        if token == b"(":
            take()
            value = alternative()
            require(take() == b")", "unbalanced path")
        elif token == b"!":
            take()
            require(IRI.fullmatch(take()), "unsupported negated label")
            value = ("unknown",)
        else:
            label = take()
            require(IRI.fullmatch(label), "expected predicate")
            value = ("label", label)
        if token in (b"*", b"+", b"?"):
            kind = {b"*": "star", b"+": "plus", b"?": "maybe"}[take()]
            value = (kind, value)
        return ("inverse", value) if inverse else value

    def sequence():
        route = unit()
        while token == b"/":
            take()
            route = ("sequence", route, unit())
        return route

    def alternative():
        route = sequence()
        while token == b"|":
            take()
            route = ("either", route, sequence())
        return route

    result = alternative()
    require(token is None, "path suffix")
    return result


def labels(expr, backwards):
    """An unknown nested body gives no edge guarantee."""
    if expr[0] == "inverse":
        return labels(expr[1], not backwards)
    if expr[0] == "either":
        left, right = (labels(side, backwards) for side in expr[1:])
        return left + right if left and right else ()
    if expr[0] == "label":
        return ((expr[1], backwards),)
    return ()


def branches(raw):
    fresh = 0

    def combine(left, right):
        require(len(left) * len(right) <= 256, "oversized union expansion")
        return [x + y for x, y in product(left, right)]

    def lower(a, expr, b):
        nonlocal fresh
        tag = expr[0]
        if tag == "inverse":
            return lower(b, expr[1], a)
        if tag == "label":
            return [(edge(a, expr[1], b),)]
        if tag == "either":
            return lower(a, expr[1], b) + lower(a, expr[2], b)
        if tag == "sequence":
            h = f"?h{fresh}".encode()
            fresh += 1
            return combine(lower(a, expr[1], h), lower(h, expr[2], b))
        if tag in ("star", "plus", "maybe"):
            choices = labels(expr[1], False)
            if choices:
                return [(Arc(a, b, tag, choices),)]
            if tag != "plus":
                return [(Arc(a, b, "identity"),)]
        return [(Arc(a, b, "unknown"),)]

    result = [()]
    for left, tokens, right in path_tokens(raw):
        if len(tokens) == 1 and VARIABLE.fullmatch(tokens[0]):
            extra = [(edge(left, tokens[0], right),)]
        else:
            extra = lower(left, syntax(tokens), right)
        result = combine(result, extra)
    return tuple(Clause(items) for items in result)


def read(case):
    start, end = b"SELECT * WHERE { ", b" }"
    require(case.query.startswith(start) and case.query.endswith(end), "changed projection")
    if case.category in ("paths", "c2rpqs"):
        result = branches(case.query[len(start):-len(end)])
    else:
        result = (direct(*parse(case.query)),)
    require(result and all(c.required for c in result), "empty pattern")
    for clause in result:
        require({v.decode("ascii")[1:] for v in clause.names if v.startswith(b"?x")} == case.variables,
                "visible variable disagreement")
    return result


def corpus(path):
    items = {item.key: read(item) for item in pinned(path)}
    require(tuple(items) == ORDER, "changed query order")
    return items
