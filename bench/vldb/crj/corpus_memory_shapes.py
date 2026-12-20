"""Recognize only the needed WDBench fragment and derive single-edge lower witnesses."""
from dataclasses import dataclass
from itertools import product
import re

from corpus_pack import require

VARIABLE = re.compile(r"\?x[0-9]+")
IRI = re.compile(r"<[^<>\\\s]*>")
SPECIAL = re.compile(r"<[^<>\\\s]*>|[()*/|^?+!]")
TRIPLE = re.compile(r"(\S+)\s+(\S+)\s+(\S+)(?:\s*\.\s*|$)")


@dataclass(frozen=True)
class Path:
    # A nullable expression accepts the empty path at a graph node. Each
    # listed oriented label suffices on its own to satisfy the expression.
    nullable: bool
    edges: tuple

    def inverse(self):
        return Path(self.nullable, tuple((p, not inv) for p, inv in self.edges))

    def chain(self, right):
        return Path(self.nullable and right.nullable,
                    (self.edges if right.nullable else ()) + (right.edges if self.nullable else ()))

    def either(self, right):
        return Path(self.nullable or right.nullable, self.edges + right.edges)


def path(expression):
    """Use positively identified one-edge alternatives only. Never sum different choices."""
    tokens = SPECIAL.findall(expression)
    require("".join(tokens) == expression, "unknown path token")
    tokens.reverse()

    def unit():
        inverse = bool(tokens and tokens[-1] == "^")
        if inverse:
            tokens.pop()
        t = tokens.pop()
        if t == "(":
            node = parse()
            require(tokens.pop() == ")", "missing close")
        elif t == "!":
            require(IRI.fullmatch(tokens.pop()), "unsupported negation")
            node = Path(False, ())
        else:
            require(IRI.fullmatch(t), "unknown edge")
            node = Path(False, ((t, False),))
        if tokens and tokens[-1] in ("*", "+", "?"):
            op = tokens.pop()
            node = Path(op != "+" or node.nullable, node.edges)
        return node.inverse() if inverse else node

    def sequence():
        node = unit()
        while tokens and tokens[-1] == "/":
            tokens.pop()
            node = node.chain(unit())
        return node

    def parse():
        node = sequence()
        while tokens and tokens[-1] == "|":
            tokens.pop()
            node = node.either(sequence())
        return node

    result = parse()
    require(not tokens, "trailing path tokens")
    return result


def atom(text, resolve):
    def slot(t):
        if VARIABLE.fullmatch(t):
            return t
        require(IRI.fullmatch(t), "unhandled term")
        return resolve(t)

    s, p, o = text
    s, o = slot(s), slot(o)
    if IRI.fullmatch(p) or VARIABLE.fullmatch(p):
        return [(s, slot(p), o)], False
    return [(o, resolve(label), s) if inv else (s, resolve(label), o)
            for label, inv in path(p).edges], True


def mandatory(case, resolve):
    """After the initial BGP allow only left joins. Nothing may filter survivors."""
    query = case.query.decode()
    require(query.startswith("SELECT * WHERE { ") and query.endswith(" }"), "query wrapper")
    body = query.removeprefix("SELECT * WHERE { ").removesuffix(" }").strip()
    chunks = re.split(r"\s+OPTIONAL\s*\{\s*", body)
    parts, paths, topology = [], 0, []
    identity = False
    depth = 0
    for i, chunk in enumerate(chunks):
        depth += int(i > 0)
        pos = 0
        triples = []
        while hit := TRIPLE.match(chunk, pos):
            alternatives, is_path = atom(hit.groups(), resolve)
            require(not i or not is_path, "unexpected optional path")
            if not i:
                s, p, o = hit.groups()
                topology.append(tuple(t for t in (s, p, o) if VARIABLE.fullmatch(t)))
                identity = bool(is_path and VARIABLE.fullmatch(s) and VARIABLE.fullmatch(o) and path(p).nullable)
            paths += int(is_path)
            triples.append(alternatives)
            pos = hit.end()
        tail = chunk[pos:].strip()
        require(triples and not tail.strip("} \t"), "unsupported group")
        depth -= tail.count("}")
        require(depth >= 0, "negative optional depth")
        parts.append(triples)
    require(depth == 0, "open optional")
    # Choosing a positive arm of every OPTIONAL recursively is also safe.
    # Project only complete mandatory or all-inner groups, never arbitrary
    # mixtures of optional bindings, since later groups may share variables.
    choices = list(product(*parts[0]))
    optional = [alts[0] for group in parts[1:] for alts in group]
    shape = dict(atoms=len(parts[0]), optional=len(optional), paths=paths,
                 identity=identity and len(parts[0]) == 1)
    return choices, optional, shape, topology
