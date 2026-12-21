"""Independent explicit pair bags for tiny graphs, without the Java parser or forest plan."""
from collections import Counter
from itertools import product
from random import Random

from .fixtures import A, B, C, GRAPH, MISS, P, Q, R, TYPED

X, Y, Z = "?x", "?y", "?z"


def relation(db, path, left, right):
    if isinstance(path, str):
        return Counter((s, o) for s, p, o in db if p == path)
    op, child, *rest = path
    if op == "^":
        return Counter({(v, u): count for (u, v), count in relation(db, child, right, left).items()})
    if op == "|":
        return relation(db, child, left, right) + relation(db, rest[0], left, right)
    if op == "/":
        out = Counter()
        first = relation(db, child, left, None)
        last = relation(db, rest[0], None, right)
        for (u, v), n in first.items():
            for (a, b), k in last.items():
                if a == v:
                    out[u, b] += n * k
        return out
    pairs = set(relation(db, child, None, None))
    if op in ("*", "+"):
        while True:
            more = {(u, z) for u, v in pairs for w, z in pairs if v == w} - pairs
            if not more:
                break
            pairs.update(more)
    if op in ("*", "?"):
        nodes = {x for s, _, o in db for x in (s, o)}
        nodes.update(v for v in (left, right) if v is not None and not v.startswith("?"))
        pairs.update((x, x) for x in nodes)
    return Counter(pairs)


def term(path):
    if isinstance(path, str):
        return path
    op, child, *rest = path
    if op == "^":
        return f"^({term(child)})"
    if rest:
        return f"({term(child)}{op}{term(rest[0])})"
    return f"({term(child)}){op}"


def text(atoms):
    body = " . ".join(f"{a} {term(path)} {b}" for a, path, b in atoms)
    return "SELECT * WHERE { " + body + " }"


def extend(db, before, atom):
    a, p, b = atom
    if isinstance(p, str) and p.startswith("?"):
        hits = db
    else:
        hits = [(x, None, y) for x, y in relation(db, p, a, b).elements()]
    for row, triple in product(before, hits):
        candidate = row.copy()
        for key, value in zip(atom, triple, strict=True):
            if value is None:
                continue
            if isinstance(key, str) and key.startswith("?"):
                if candidate.setdefault(key, value) != value:
                    break
            elif key != value:
                break
        else:
            yield candidate


def explicit(db, atoms):
    rows = [{}]
    for atom in atoms:
        rows = list(extend(db, rows, atom))
    return rows


def graph(mask):
    nodes = [f"<urn:mask:{mask}:{i}>" for i in range(3)]
    db = [(node, R, node) for node in nodes]
    for i, j in product(range(3), repeat=2):
        if mask & (1 << (3 * i + j)):
            db.append((nodes[i], P, nodes[j]))
            db.append((nodes[j], Q, nodes[(i + 1) % 3]))
    return nodes[0], db


def patterns(a):
    union = ("|", P, Q)
    for path in (("*", P), ("+", P), ("?", P), ("+", union), ("*", ("|", P, P)),
                 ("+", ("|", ("^", P), Q)), ("?", union), ("^", ("+", Q)), ("|", P, P),
                 ("/", P, Q), ("/", ("^", P), Q), ("/", P, ("*", Q)), ("/", ("*", P), ("+", Q)),
                 ("|", ("/", P, ("*", Q)), ("/", Q, ("*", P))), ("^", ("/", P, ("?", Q)))):
        yield [(X, path, a)]
    yield [(a, ("*", P), X), (X, Q, Y), (X, Q, Z)]
    yield [(a, ("+", Q), X), (X, P, Y), (Y, Q, Z), (Y, R, Y)]
    yield [(X, ("?", Q), a), (X, ("+", P), a)]
    yield [(X, ("*", P), a), (X, P, Y), (X, Q, Y)]
    yield [(X, ("+", P), a), (X, P, Y), (X, P, Y)]
    yield [(a, P, X), (Y, ("/", P, ("*", Q)), a)]
    yield [(X, "?p", a), (X, ("*", P), a)]
    yield [(a, ("*", P), X), (X, ("+", Q), Y), (Y, P, Z)]


def unanchored():
    for path in (("*", P), ("+", P), ("?", ("|", P, Q)), ("/", ("^", P), Q),
                 ("|", P, Q), ("+", ("|", P, Q))):
        yield [(X, path, Y)]
        if path[0] != "/":
            yield [(X, path, X)]
    yield [(X, P, Y), (Y, Q, Z), (Y, P, X)]
    yield [(X, P, Y), (Z, ("*", Q), Y)]


def colored():
    for a in (A, B, C, MISS):
        yield from patterns(a)
    yield from unanchored()
    yield [(X, ("/", ("*", P), ("*", Q)), MISS)]
    yield [(X, ("*", P), MISS), (X, ("*", Q), X)]
    yield [(A, ("?", P), A), (A, ("+", P), X)]
    yield [(X, ("*", R), A), (Y, ("*", R), B), (A, R, Z)]
    yield [(A, ("*", R), X), (X, ("^", R), Y), (Y, ("?", P), Z)]
    choices = [P, Q, R, ("^", P), ("?", R), ("+", P), ("*", Q), ("|", Q, R),
               ("/", Q, R), ("/", ("+", P), ("*", Q)), ("*", ("|", ("^", P), Q))]
    rng = Random(598120)
    for _ in range(192):
        terms = [rng.choice((A, B, C, MISS))]
        atoms = []
        for label in range(rng.randint(1, 4)):
            x, y = rng.choice(terms), f"?x{label}"
            route = rng.choice(choices)
            atoms.append((x, route, y) if rng.randrange(2) else (y, route, x))
            terms.append(y)
        yield atoms


def paired(anchor):
    # Include the two pending WDBench shapes, their reversals and operations
    # with the same label on both sides of the interior state.
    for left, right in ((P, P), (P, Q), (("^", P), Q), (P, ("^", Q)),
                        (P, ("*", Q)), (("*", P), Q),
                        (("^", Q), ("*", ("^", P))), (("*", ("^", Q)), ("^", P))):
        for outer in ("+", "*"):
            route = (outer, ("/", left, right))
            yield [(anchor, route, X)]
            yield [(X, route, anchor)]
    yield [(anchor, ("+", ("^", ("/", P, ("*", Q)))), X), (X, P, Y)]
    yield [(X, ("*", ("/", ("^", P), Q)), anchor), (X, ("+", ("/", Q, P)), Y)]
    yield [(anchor, ("*", ("/", P, Q)), X), (anchor, ("+", ("/", P, ("*", Q))), X)]
    yield [(X, ("+", ("/", ("^", P), Q)), anchor), (X, "?p", Y), (Y, ("*", ("/", P, Q)), Y)]


def paired_open():
    for route in (("+", ("/", P, Q)), ("*", ("/", P, ("*", Q))), ("+", ("/", ("*", P), Q)),
                  ("*", ("/", ("^", P), Q))):
        yield [(X, route, Y)]
        yield [(X, route, X)]


SUITES = ("typed", "canonical", "masks", "paired")


def bags(suite):
    if suite in ("typed", "canonical"):
        dataset = GRAPH
        if suite == "canonical":
            adjusted = TYPED.replace("01", "2", 1)
            dataset = [(s, p, adjusted if o == TYPED else o) for s, p, o in GRAPH]
        return dataset, [(text(q), explicit(dataset, q)) for q in colored()]
    if suite not in ("masks", "paired"):
        raise ValueError("unknown fixture")
    all_rows, tests, free = [], [], {}
    if suite == "paired":
        base = bags("canonical")[0]
        all_rows.extend(base)
        tests.extend((text(q), explicit(base, q)) for anchor in (A, C, MISS) for q in paired(anchor))
        for q in paired_open():
            free[text(q)] = explicit(base, q)
    for mask in range(512):
        anchor, db = graph(mask)
        all_rows.extend(db)
        specific = paired(anchor) if suite == "paired" else patterns(anchor)
        tests.extend((text(q), explicit(db, q)) for q in specific)
        for q in paired_open() if suite == "paired" else unanchored():
            # These free patterns are connected, so one mapping cannot cross components.
            free.setdefault(text(q), []).extend(explicit(db, q))
    return all_rows, tests + list(free.items())


def cases(suite):
    db, questions = bags(suite)
    return db, [(query, len(rows)) for query, rows in questions]


def negatives():
    return [
        ("SELECT ?x WHERE { ?x " + P + " ?y }", "projection"),
        (text([(X, ("+", ("/", ("/", P, Q), P)), A)]), "nested"),
        (text([(X, ("+", ("/", ("*", P), ("*", Q))), A)]), "nested"),
        (text([(X, ("?", ("/", P, Q)), A)]), "nested"),
        ("SELECT * WHERE { ?x !" + P + " ?y }", "operator"),
        (text([(X, "?p", Y), (Y, "?p", Z)]), "predicate_join"),
        (text([(X, P, Y), (Y, Q, Z), (Z, R, X)]), "cycle"),
        (text([(X, ("*", P), Y), (Y, ("+", Q), Z)]), "no_seed"),
        ("SELECT * WHERE { ?x " + P + " ?y OPTIONAL { ?y " + Q + " ?z } }", "algebra"),
        (text([(X, P, '"literal"')]), "constant"),
        (text([(A, P, f"?v{i}") for i in range(32)]), "overflow"),
    ]
