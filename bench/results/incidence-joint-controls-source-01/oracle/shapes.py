"""Sufficient conditions for the count of a complete, fixed-predicate plain BGP."""
from collections import Counter
import re
from common import IRI, require

VAR = r"\?[A-Za-z_0-9]+"
TERM = rf"(?:{VAR}|<{IRI}>)"
TRIPLE = re.compile(rf"({TERM})[ \t\r\n]+({TERM})[ \t\r\n]+({TERM})")
SPACE = " \t\r\n"
MOTIFS = ("left_only_pair", "right_only_pair", "fresh_same", "fresh_same_shared_leaf",
          "same_anchor", "same_alias", "fresh_mixed", "other_mixed")


def var(x):
    return x.startswith("?")


def unsupported(text):
    # Explanatory buckets only. No recovery or rewriting of a rejected body.
    stripped = re.sub(r"<[^<>]*>|\?[A-Za-z_0-9]+", "@", text)
    if re.search(r"\bOPTIONAL\b", stripped, re.I):
        return "unsupported_optional"
    if re.search(r"\b(?:UNION|FILTER|BIND|VALUES|MINUS|SELECT|GRAPH|SERVICE)\b", stripped, re.I):
        return "unsupported_construct"
    if re.search(r"[/|^!*+?]", stripped):
        return "unsupported_path_or_operator"
    return "unsupported_grammar"


def parse(text):
    if not text or len(text) > 16_384:
        return (), "unsupported_size"
    rest = text.strip(SPACE)
    result = []
    while rest:
        match = TRIPLE.match(rest)
        if not match:
            return (), unsupported(text)
        result.append(match.groups())
        if len(result) > 64:
            return (), "unsupported_size"
        rest = rest[match.end():].lstrip(SPACE)
        if rest:
            if not rest.startswith("."):
                return (), unsupported(text)
            rest = rest[1:].lstrip(SPACE)
    if not result:
        return (), "unsupported_grammar"
    if any(var(p) for _, p, _ in result):
        return (), "unsupported_predicate_variable"
    return tuple(result), None


def powers(atoms, index):
    x, p, y = atoms[index]
    if not (var(x) and var(y) and x != y):
        return None
    used = {x, y}
    i = j = 0
    for k, (s, predicate, o) in enumerate(atoms):
        if index == k:
            continue
        if predicate != p:
            return None
        if s == x:
            leaf = o
            i += 1
        elif o == y:
            leaf = s
            j += 1
        else:
            return None
        if not var(leaf) or leaf in used:
            return None
        used.add(leaf)
    return i, j


def full(atoms):
    solutions = [(k, exp) for k in range(len(atoms)) if (exp := powers(atoms, k)) is not None]
    if solutions:
        require(len({exp for _, exp in solutions}) == 1, "ambiguous exponents")
        k, (i, j) = solutions[0]
        kind = "count_joint" if i and j else "count_star" if i+j else "count_edge"
        return kind, k, i, j
    if any(not var(t) for s, p, o in atoms for t in (s, o)):
        return "blocked_constant", None, None, None
    if len({p for s, p, o in atoms}) > 1:
        return "blocked_mixed", None, None, None
    return "blocked_alias_or_topology", None, None, None


def windows(atoms):
    """Structural contrasts. A strict three-atom reduction need not answer its enclosing request."""
    frequency = Counter(t for s, _, o in atoms for t in (s, o))
    for k, (x, p, y) in enumerate(atoms):
        left = [(a, q, u) for a, (s, q, u) in enumerate(atoms) if a != k and s == x]
        right = [(b, r, v) for b, (v, r, o) in enumerate(atoms) if b != k and o == y]
        hits = Counter()
        if var(x) and var(y) and x != y:
            for label, sides in (("left_only_pair", left), ("right_only_pair", right)):
                hits[label] = sum(q == p and var(u) and u not in (x, y) for _, q, u in sides)
        for a, q, u in left:
            for b, r, v in right:
                if a == b:
                    continue
                terms = (x, y, u, v)
                fixed = not all(map(var, terms))
                alias = len(set(terms)) != 4
                if not (p == q == r):
                    key = "other_mixed" if fixed or alias else "fresh_mixed"
                elif fixed:
                    key = "same_anchor"
                elif alias:
                    key = "same_alias"
                elif frequency[u] > 1 or frequency[v] > 1:
                    key = "fresh_same_shared_leaf"
                else:
                    key = "fresh_same"
                hits[key] += 1
        yield k, p, {name: hits[name] for name in MOTIFS}


def classify(body):
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return "unsupported_encoding", (), None, []
    atoms, failure = parse(text)
    if failure:
        return failure, (), None, []
    kind, k, i, j = full(atoms)
    center = None if k is None else (k, i, j)
    return kind, atoms, center, list(windows(atoms))
