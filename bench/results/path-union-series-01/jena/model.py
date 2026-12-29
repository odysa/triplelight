"""Parse the finite RDF alphabet and evaluate registered cases independently."""

from collections import Counter, defaultdict
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
SUITE = "8c4ed4d736a561ccb018db105cfb809f9d65c523f829877e7fe5942c2d27f7a9"
RUNTIME = "17eb44a08caf7b73e4c3ae041613e21ead7c7e894d07d5e1b68b6d7add33ed4d"
BODY_LIMIT = 32 << 20
NAME = re.compile(r"https://example[.]org/union/[A-Za-z0-9_-]+")
TERM = r"(<https://example[.]org/union/[A-Za-z0-9_-]+>|_:[A-Z])"
TRIPLE = re.compile(TERM + r" <https://example[.]org/union/([a-z0-9]+)> " + TERM + r" \.")
SLICES = {"slice": "base", "slice_swapped": "swapped"}


def check(value, why):
    if not value:
        raise ValueError(why)


def digest(raw):
    return sha256(raw).hexdigest()


def file_hash(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def wire(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def parse(raw):
    def unique(items):
        obj = dict(items)
        check(len(obj) == len(items), "duplicate JSON key")
        return obj

    def invalid(value):
        raise ValueError("illegal JSON number")

    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid)


def srj(body):
    check(0 < len(body) <= BODY_LIMIT, "response size")
    obj = parse(body)
    check(type(obj) is dict and set(obj) == {"head", "results"}
          and obj["head"] == {"vars": ["x"]}, "projection")
    table = obj["results"]
    check(type(table) is dict and set(table) == {"bindings"}, "results envelope")
    rows = table["bindings"]
    check(type(rows) is list and len(rows) <= 100_000, "row count")
    items = []
    for row in rows:
        check(type(row) is dict and set(row) == {"x"}, "unbound or extra term")
        cell = row["x"]
        check(type(cell) is dict and set(cell) == {"type", "value"}, "term shape")
        kind, value = cell["type"], cell["value"]
        check(type(value) is str and value and all(ch.isprintable() and not ch.isspace() for ch in value),
              "invalid term text")
        if kind == "uri":
            check(NAME.fullmatch(value), "outside IRI alphabet")
            items.append("<" + value + ">")
        else:
            check(kind == "bnode", "unexpected term kind")
            items.append("_:" + value)
    return items


def bag(items):
    named, anon = Counter(), Counter()
    for term in items:
        (anon if term.startswith("_:") else named)[term] += 1
    return dict(named=sorted(named.items()), blank=sorted(anon.values()))


def sequence(items):
    blanks = {}
    return [blanks.setdefault(x, f"_:b{len(blanks)}") if x.startswith("_:") else x for x in items]


def reachable(edges, target=None):
    """Boolean Warshall per weak component. Start with edges, never the identity."""
    adj, undirected = defaultdict(set), defaultdict(set)
    for x, y in edges:
        adj[x].add(y)
        undirected[x].add(y)
        undirected[y].add(x)
    left = set(undirected)
    result = set()
    while left:
        component = [left.pop()]
        for v in component:
            for u in undirected[v]:
                if u in left:
                    left.remove(u)
                    component.append(u)
        key = {v: 1 << i for i, v in enumerate(component)}
        if target is not None and target not in key:
            continue
        bits = [sum(key[u] for u in adj.get(v, ())) for v in component]
        for i in range(len(component)):
            mark = 1 << i
            updated = bits[i]
            for j, row in enumerate(bits):
                if row & mark:
                    bits[j] |= updated
        result.update(v for v, row in zip(component, bits) if row & key[target or v])
    return result


def truth(data, pressure):
    g = defaultdict(set)
    domain = set()
    lines = data.decode("ascii").splitlines()
    for text in lines:
        match = TRIPLE.fullmatch(text)
        check(match is not None, "unsupported fixture triple")
        s, p, o = match.groups()
        check((s, o) not in g[p], "duplicate triple")
        g[p].add((s, o))
        domain.update((s, o))
    a, b = g["a"], g["b"]
    union = a | b
    base = reachable(union)
    both = frozenset(("a", "b"))
    cache = {both: base}
    named = lambda value: "<https://example.org/union/" + value + ">"
    center = named("a")
    repeated = [named(s) for s in ("a", "a", "tail", "z", "root")]
    model = {
        "constant": reachable(union, center),
        "single": reachable(b),
        "inverse_arm": reachable(a | {(o, s) for s, o in b}),
        "sequence": reachable(a | {(s, v) for s, t in b for u, v in b if t == u}),
        "selective": base & {center},
        "prebound": [x for x in repeated if x in base],
    }
    # First arm-major occurrence is the stronger TripleLight contract.
    schedules = dict(base=["a", "b"], swapped=["b", "a"], duplicate=["a", "b", "a", "absent"],
                     outer_reverse=["a", "b"], ordered=["b", "a"], one_resolved=["a", "absent"],
                     missing=["absent", "unknown"])
    if pressure:
        pair = ["pressure0", "pressure1"]
        schedules.update(pressure_empty=pair, pressure_ring=pair+["ring"],
                         pressure_ring_first=["ring"]+pair)
    else:
        arms = [f"arm{i}" for i in range(8)]
        schedules.update(blank_mixed=["blank0", "blank1"], no_candidates=["sink0", "sink1"],
                         mixed=["mix0", "mix1"], mixed_reverse=["mix1", "mix0"],
                         skew=["hub0", "hub1"], acyclic=["dag0", "dag1"],
                         dense=["dense0", "dense1"], eight=arms,
                         eight_effective=arms+["arm2", "absent"], nine=arms+["arm8"])
        blank = reachable(g["blank0"] | g["blank1"])
        model["blank_join"] = [x for x, _ in g["blank0"] if x in blank]
        model["identity"] = domain
    for key, names in schedules.items():
        labels = frozenset(names)
        if labels not in cache:
            cache[labels] = reachable(set().union(*(g[p] for p in names)))
        cyclic = cache[labels]
        starts = {}
        for name in names:
            for value in sorted({x for x, _ in g[name] if x in cyclic},
                                key=lambda x: (x.startswith("_:"), x)):
                starts[value] = None
        model[key] = sorted(starts) if key == "ordered" else list(starts)
    for key, parent in SLICES.items():
        model[key] = model[parent][1:3]
    strict = set(schedules) | set(SLICES)
    return {k: list(v) if k in strict else sorted(v) for k, v in model.items()}, strict


def panel(pressure, scale=1):
    check(file_hash(HERE/"suite.py") == SUITE, "suite changed")
    sys.path.insert(0, str(HERE))
    import suite
    check(Path(suite.__file__).resolve() == HERE/"suite.py", "wrong generator")
    data, cases = suite.prepare(scale, pressure)
    expected, strict = truth(data, pressure)
    check(len(cases) == (18 if pressure else 27) and cases.keys() == expected.keys(), "template set")
    for name, case in cases.items():
        values = expected[name]
        check(bag(case["expected"]) == bag(values), "model bag " + name)
        check(case["order"] is (name in strict), "model order policy " + name)
        if name in strict:
            check(sequence(values) == sequence(case["expected"]), "model order " + name)
        check(("ORDER BY" in case["query"]) == (name == "ordered"), "ORDER BY drift")
        check(("LIMIT" in case["query"]) == (name in SLICES), "LIMIT drift")
    return data, cases, expected, strict


def score(name, values, expected, strict):
    wanted = expected[name]
    same_bag = bag(values) == bag(wanted)
    same_order = sequence(values) == sequence(wanted)
    if name in SLICES:
        full = expected[SLICES[name]]
        check(not bag(full)["blank"] and len(full) >= 3, "slice domain")
        legal = len(values) == 2 and Counter(values) <= Counter(full)
        mode = "unordered_slice"
    elif name == "ordered":
        legal = same_bag and same_order
        mode = "ordered"
    else:
        legal = same_bag
        mode = "bag"
    return dict(case=name, mode=mode, rows=len(values), blank=bag(values)["blank"],
                bag_sha256=digest(wire(bag(values))), order_sha256=digest(wire(sequence(values))),
                semantic=legal, registered=same_bag and (name not in strict or same_order),
                same_bag=same_bag, same_order=same_order if name in strict else None,
                observed_slice=values if name in SLICES else None)
