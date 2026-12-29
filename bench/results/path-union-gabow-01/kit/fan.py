"""Cycles via earlier siblings. Independent relation certificate over N-Triples bytes."""

from io import BytesIO

from suite import require

SIZES = (32, 128, 512, 1024)


def prepare(sizes=SIZES):
    buf, cases = BytesIO(), {}
    for n in sizes:
        root = f"<urn:u:{n:04d}:"
        vertices = [root + f"v{i:04d}>" for i in range(n)]
        p, q = root + "p>", root + "q>"
        for i, x in enumerate(vertices):
            ends = range(1, n) if i == 0 else (0,) if i == 1 else range(1, i)
            prefix = f"{x} {q if i else p} ".encode()
            for j in ends:
                buf.write(prefix + vertices[j].encode() + b" .\n")
        for a, b in ((p, q), (q, p)):
            name = f"fan{n:04d}" + ("" if a == p else "_swapped")
            cases[name] = dict(
                query=f"SELECT ?x WHERE {{ ?x ({a}|{b})+ ?x . }} ORDER BY ?x",
                expected=vertices,
                order=True,
                group=f"fan{n:04d}",
                policy="on",
                stats=dict(arms=2, candidates=n, rows=n),
            )
    return buf.getvalue(), cases


def verify(data, cases, sizes=SIZES):
    """Every line is legal. Strict sorting and the exact degree sequence force every edge."""
    nodes, expected = {}, {}
    for n in sizes:
        domain = [f"<urn:u:{n:04}:v{x:04}>" for x in range(n)]
        for x, v in enumerate(domain):
            nodes[v.encode()] = n, x
            expected[v.encode()] = max(1, x - 1) if x else n - 1
        for label, pair in (("", "pq"), ("_swapped", "qp")):
            name = "fan%04d%s" % (n, label)
            path = "|".join(f"<urn:u:{n:04}:{a}>" for a in pair)
            case = cases[name]
            require(
                case["query"] == "SELECT ?x WHERE { ?x (" + path + ")+ ?x . } ORDER BY ?x",
                "swapped predicate order",
            )
            require(
                case["expected"] == domain
                and case["order"]
                and case["policy"] == "on"
                and case["stats"] == dict(arms=2, candidates=n, rows=n),
                "fan reference",
            )
    require(len(cases) == 2 * len(sizes), "fan case population")
    last = b""
    predicates = {n: (f"<urn:u:{n:04}:p>".encode(), f"<urn:u:{n:04}:q>".encode()) for n in sizes}
    for line in BytesIO(data):
        require(line > last, "duplicate or unsorted edge")
        last = line
        x, p, y, dot = line.split(b" ")
        require(x in nodes and y in nodes and dot == b".\n", "bad fan edge")
        n, i = nodes[x]
        m, j = nodes[y]
        require(n == m and predicates[n][i > 0] == p, "edge label")
        require(i == 0 and j > 0 or (i, j) == (1, 0) or 0 < j < i, "illegal neighbor")
        expected[x] -= 1
    require(not any(expected.values()), "missing arc")
    # Hence every vertex reaches 0, 0 reaches every vertex, and 0 reaches itself via 1.


def model(n, arm, swapped):
    """Conditional on rank order and predicate order. Logical calls are uninstrumented."""
    require(n >= 3 and arm in ("K", "G"), "model scope")
    logical = n * (n + 1) // 2 if arm == "K" else 3 * n - 4
    q_hits = 1 + ((n - 3) * (n - 2) // 2 if arm == "K" else 0)
    hits = q_hits if swapped else n - 2
    return dict(logical_calls=logical, early_hits=hits, edge_seeks=2 * logical - hits)
