"""Original synthetic RDF family. Truth is per-start positive reachability, never SCC."""

from collections import defaultdict
from hashlib import sha256
import json


def require(ok, why):
    if not ok:
        raise ValueError(why)


def wire(value):
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False) + "\n"
    ).encode("ascii")


def digest(data):
    return sha256(data).hexdigest()


def iri(name):
    return f"<https://example.org/union/{name}>"


def key(x):
    return (x.startswith("_:"), x)


def positive(edges, target=None):
    """At least one step. Search once per root. Avoid transitive-pair storage."""
    adj = defaultdict(set)
    for x, y in edges:
        adj[x].add(y)
    hits = set()
    for start in adj:
        goal = start if target is None else target
        seen = set()
        todo = list(adj[start])
        while todo:
            y = todo.pop()
            if y == goal:
                hits.add(start)
                break
            if y not in seen:
                seen.add(y)
                todo.extend(adj.get(y, ()))
    return hits


def links(names):
    return "(" + "|".join(map(iri, names)) + ")+"


def graph(scale, pressure, boundary_depth=0):
    edges = defaultdict(set)

    def put(p, x, y):
        def v(s):
            return s if s.startswith("_:") else iri(s)

        edges[p].add((v(x), v(y)))

    # On the first arm, m has only a sink. It must still precede the
    # second arm's z. The a and z nodes form a mixed two-cycle.
    put("a", "a", "z")
    put("a", "m", "tail")
    put("b", "m", "m")
    put("b", "z", "a")
    put("b", "root", "a")
    put("a", "u", "v")
    put("b", "u", "v")
    put("b", "v", "u")
    if pressure:
        # Exactly two candidate midpoints in every chain, zero cyclic nodes.
        # A separate small ring makes a nonempty positive control.
        for j in range(pressure // 2):
            nodes = [f"f{j:05d}-{i}" for i in range(4)]
            for i in range(3):
                put("pressure" + str(i % 2), nodes[i], nodes[i + 1])
        if boundary_depth:
            # Both extra labels have equal cardinality. Only deep crosses from
            # one candidate pair to the next. The flat edge points to a sink.
            for i in range(boundary_depth // 2 - 1):
                put("deep", f"f{i:05d}-2", f"f{i + 1:05d}-1")
                put("flat", f"f{i:05d}-2", f"f{i + 1:05d}-3")
            # Rewire one acyclic edge. The number of selected triples and
            # the sole answer, at the last possible rank, stay fixed.
            for label in ("tail16", "tail32"):
                put(label, "z-rank-0", "z-rank-0")
                put(label, "w-a", "w-b")
                put(label, "w-c" if label == "tail16" else "w-b", "w-d")
        else:
            put("ring", "m", "m")
        return dict(edges)
    put("blank0", "_:A", "_:B")
    put("blank0", "_:A", "leaf")
    put("blank1", "_:B", "_:A")
    put("blank1", "_:A", "anchor")
    put("blank0", "anchor", "_:A")
    put("blank0", "_:C", "_:C")
    put("blank0", "_:D", "leaf")
    put("blank0", "_:E", "leaf")
    put("blank1", "_:E", "_:E")
    put("sink0", "src0", "end0")
    put("sink1", "src1", "end1")
    for blk in range(scale):
        tag = f"t{blk:04d}-"

        def n(i):
            return f"{tag}{i:04d}"

        # Mixed sparse returns, overlap across labels and one-way spurs.
        for j in range(32):
            lo = j * 8
            for k in range(5):
                put(f"mix{k % 2}", n(lo + k), n(lo + (k + 1) % 5))
            put("mix1", n(lo), n(lo + 1))
            put("mix0", n(lo + 5), n(lo + 5))
            put("mix1", n(lo + 6), n(lo + 5))
            put("mix0", n(lo + 5), n(lo + 7))
        for i in range(96):
            put("hub0", n(300), n(301 + i))
            if i % 8 == 0:
                put("hub1", n(301 + i), n(300))
        for i in range(31):
            put(f"dag{i % 2}", n(400 + i), n(401 + i))
        # Every edge of the dense component belongs to a return walk.
        for i in range(20):
            for j in range(20):
                if i != j:
                    put(f"dense{(i + j) % 2}", n(500 + i), n(500 + j))
        for i in range(8):
            put(f"arm{i}", n(600 + i), n(600 + (i + 1) % 8))
        put("arm8", n(608), n(608))
    return dict(edges)


def monotone_returns(edges):
    # A positive return made of nondecreasing edges must stay constant.
    # This certificate is linear even for the long stack-refusal fixture.
    self_loops = set()
    for u, v in edges:
        require(u <= v, "descending edge in monotone fixture")
        if u == v:
            self_loops.add(u)
    return self_loops


def prepare(scale=1, pressure=0, boundary_depth=0):
    require(type(scale) is int and 1 <= scale <= 16, "scale")
    require(
        type(pressure) is int
        and (not pressure or (scale == 1 and 128 <= pressure <= 65536 and pressure % 2 == 0)),
        "pressure",
    )
    require(
        type(boundary_depth) is int
        and (boundary_depth == 0 or (boundary_depth in (256, 8194) and scale == 1 and pressure == 0)),
        "boundary depth",
    )
    g = graph(scale, 65534 if boundary_depth else pressure, boundary_depth)
    lines = [f"{x} {iri(p)} {y} .\n" for p, rel in g.items() for x, y in rel]
    data = "".join(sorted(lines)).encode()
    cases = {}

    def add(name, pattern, truth, *, order=False, policy="off", stats=None, group=None, tail=""):
        require(name not in cases and len(truth) <= 100000, name)
        text = "SELECT ?x WHERE { " + pattern + " }" + tail
        rows = list(truth) if order else sorted(truth, key=key)
        cases[name] = dict(query=text, expected=rows, order=order, policy=policy, stats=stats, group=group)

    def union(name, names, group=None, policy="on", post="", outer=False, window=None):
        rels = [g.get(k, set()) for k in names]
        joined = set().union(*rels)
        cyclic = monotone_returns(joined) if policy == "pressure" else positive(joined)
        starts = [x for r in rels for x in sorted({x for x, _ in r if x in cyclic}, key=key)]
        first = list(dict.fromkeys(x for x in starts if x in cyclic))
        candidates = {x for x, y in joined} & {y for x, y in joined}
        stats = dict(arms=len(set(names) & g.keys()), candidates=len(candidates), rows=len(cyclic))
        expr = links(names)
        if outer:
            expr = "^(" + expr + ")"
        tail = ""
        if window:
            a, b = window
            first = first[a : a + b]
            tail = f" LIMIT {b} OFFSET {a}"
        if post:
            tail = post
            first = sorted(first, key=key)
        add(name, f"?x {expr} ?x .", first, order=True, policy=policy, stats=stats, group=group, tail=tail)

    union("base", ["a", "b"], "small")
    union("swapped", ["b", "a"], "small")
    union("duplicate", ["a", "b", "a", "absent"], "small")
    union("slice", ["a", "b"], window=(1, 2))
    union("slice_swapped", ["b", "a"], window=(1, 2))
    union("outer_reverse", ["a", "b"], outer=True)
    union("ordered", ["b", "a"], post=" ORDER BY ?x")
    union("one_resolved", ["a", "absent"])
    union("missing", ["absent", "unknown"], policy="observe")
    a, b = g["a"], g["b"]
    joined = a | b
    expr = links(["a", "b"])
    constant = iri("a")
    add("constant", f"?x {expr} {constant} .", positive(joined, constant))
    add("single", f"?x {iri('b')}+ ?x .", positive(b))
    add("inverse_arm", f"?x ({iri('a')}|^{iri('b')})+ ?x .", positive(a | {(y, x) for x, y in b}))
    seq = {(x, z) for x, y in b for u, z in b if y == u}
    add("sequence", f"?x ({iri('a')}|({iri('b')}/{iri('b')}))+ ?x .", positive(a | seq))
    add("selective", f"?x {expr} ?x . FILTER(?x = {constant})", [constant], policy="observe")
    values = [iri(k) for k in ("a", "a", "tail", "z", "root")]
    add(
        "prebound",
        "VALUES ?x { " + " ".join(values) + f" }} ?x {expr} ?x .",
        [x for x in values if x in positive(joined)],
        policy="observe",
    )
    if boundary_depth:
        for label in ("flat", "deep"):
            for width in ("16", "32"):
                name = "boundary_" + label + width
                union(name, ["pressure0", "pressure1", label, "tail" + width], policy="pressure")
                cases[name]["depth"] = 2 if label == "flat" else boundary_depth
                stats = cases[name]["stats"]
                require(
                    stats == dict(candidates=65535 if width == "16" else 65536, rows=1, arms=4),
                    "transition graph",
                )
    elif pressure:
        names = ["pressure0", "pressure1"]
        union("pressure_empty", names, "pressure", policy="pressure")
        union("pressure_ring", names + ["ring"], "pressure", policy="pressure")
        union("pressure_ring_first", ["ring", *names], "pressure", policy="pressure")
    else:
        union("blank_mixed", ["blank0", "blank1"], "small")
        returners = positive(g["blank0"] | g["blank1"])
        add(
            "blank_join",
            f"?x {iri('blank0')} ?y . ?x {links(['blank0', 'blank1'])} ?x .",
            [x for x, _ in g["blank0"] if x in returners],
            policy="observe",
        )
        union("no_candidates", ["sink0", "sink1"], "small")
        union("mixed", ["mix0", "mix1"], "mixed")
        union("mixed_reverse", ["mix1", "mix0"], "mixed")
        union("skew", ["hub0", "hub1"], "skew")
        union("acyclic", ["dag0", "dag1"], "acyclic")
        union("dense", ["dense0", "dense1"], "dense")
        names = [f"arm{i}" for i in range(8)]
        union("eight", names, "eight")
        union("eight_effective", names + ["arm2", "absent"])
        union("nine", names + ["arm8"], policy="off")
        domain = {v for rel in g.values() for pair in rel for v in pair}
        add("identity", f"?x ({iri('a')}|{iri('b')})* ?x .", domain)
    return data, cases


def normalize(values, ordered):
    # Unary projection only. An unordered blank-node bijection is determined
    # by incidence multiplicities. Ordered equivalence uses first appearance.
    if ordered:
        codes = {}
        return [codes.setdefault(v, "_:b" + str(len(codes))) if v.startswith("_:") else v for v in values]
    counts = defaultdict(int)
    named = []
    for v in values:
        if v.startswith("_:"):
            counts[v] += 1
        else:
            named.append(v)
    return sorted(named), sorted(counts.values())


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate key")
    return obj


def check(case, body, reported=None):
    data = json.loads(body.decode("utf-8"), object_pairs_hook=unique)
    require(set(data) == {"head", "results"} and data["head"] == {"vars": ["x"]}, "head")
    require(set(data["results"]) == {"bindings"}, "envelope")
    bindings = data["results"]["bindings"]
    require(type(bindings) is list, "bindings")
    require(reported is None or type(reported) is int and reported == len(bindings), "IDs count")
    if len(bindings) > 100000:
        return "oversized_rows"
    got = []
    for row in bindings:
        require(type(row) is dict and set(row) == {"x"}, "row")
        cell = row["x"]
        require(type(cell) is dict and set(cell) == {"type", "value"}, "cell")
        kind, v = cell["type"], cell["value"]
        require(type(v) is str and v and kind in ("uri", "bnode"), "term")
        v.encode("utf-8")
        got.append("<" + v + ">" if kind == "uri" else "_:" + v)
    if normalize(got, False) != normalize(case["expected"], False):
        return "bag_mismatch"
    if case["order"] and normalize(got, True) != normalize(case["expected"], True):
        return "order_mismatch"
    return "match"
