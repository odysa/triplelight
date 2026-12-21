"""A finite scope matrix. Each right operand has a hand-derived, independent denotation."""
from .mutations import A, B, C, D, E, P, Q, U
from .scope_probe import GRAPH, K, W
from ..cardinality.capture import canonical
from ..cardinality.volume_packet import INTEGER, json_term, typed
from audit_pack import require
from prepare import digest

GRAPH_BYTES = "".join(" ".join(row) + " .\n" for row in GRAPH).encode()
BAGS = {
    "a": (A,), "e": (E,), "other": (W,), "free": (None,),
    "duplicate": (A, A), "mixed": (A, E, W), "holes": (None, A, A, E, None),
}


def operands():
    """The six graph edges are fixed. A missing key means unbound."""
    main = f"{B} {P} ?y"
    other, hit = f"?x {Q} {K}", f"?x {Q} {U}"
    rows = [dict(y=C), dict(y=D)]
    with_e = [dict(x=E, **r) for r in rows]
    with_a = [dict(x=A, **r) for r in rows]
    conflict = main + " OPTIONAL { " + other + " }"
    yield "optional", conflict, with_e
    yield "optional-empty", main + f" OPTIONAL {{ ?x {Q} {W} }}", rows
    yield "nested-join", "{ " + conflict + " } " + hit, []
    yield "nested-union", "{ " + conflict + " } UNION { " + main + " }", with_e + rows
    yield "minus-fresh", main + " MINUS { " + other + " }", rows
    yield "minus-intersect", main + " MINUS { " + main + " . " + hit + " }", []
    yield "bind-constant", main + f" BIND({A} AS ?x)", with_a
    yield "bind-error", main + " BIND(1/0 AS ?x)", rows
    yield "bind-exposed", main + f" BIND(IF(BOUND(?x), {W}, {K}) AS ?z)", [dict(z=K, **r) for r in rows]
    partial = f"VALUES (?x ?y) {{ (UNDEF {C}) ({A} {D}) ({E} {C}) }}"
    mixed = [dict(y=C), dict(x=A, y=D), dict(x=E, y=C)]
    yield "partial", partial, mixed
    yield "fill-hole", partial + " OPTIONAL { " + other + " }", [mixed[2], mixed[1], mixed[2]]
    yield "partial-minus", partial + " MINUS { " + other + " }", mixed[:2]
    yield "partial-bind", partial + f" BIND(IF(BOUND(?x), {W}, {K}) AS ?z)", [
        dict(z=K if "x" not in r else W, **r) for r in mixed]
    # The inner braces intentionally keep these filters inside their own group.
    yield "filter-local", "{ " + partial + " FILTER(!BOUND(?x)) }", mixed[:1]
    yield "exists-local", "{ " + partial + " FILTER EXISTS { " + other + " } }", [mixed[0], mixed[2]]
    yield "not-exists-local", "{ " + partial + " FILTER NOT EXISTS { " + other + " } }", [mixed[1]]
    yield "exists-unbound", "{ " + main + " FILTER EXISTS { " + other + " } }", rows
    yield "project", "SELECT ?y WHERE { " + conflict + " }", rows
    yield "project-keep", "SELECT ?x ?y WHERE { " + conflict + " }", with_e
    yield "distinct", "SELECT DISTINCT ?y WHERE { " + partial + " }", rows
    yield "distinct-keep", "SELECT DISTINCT ?x ?y WHERE { " + partial + " }", mixed
    yield "slice", "SELECT ?y WHERE { " + main + " } ORDER BY ?y LIMIT 1 OFFSET 1", [rows[1]]
    yield "slice-keep", "SELECT ?x ?y WHERE { " + conflict + " } ORDER BY ?y LIMIT 1", [with_e[0]]
    yield "slice-empty", "SELECT ?y WHERE { " + main + " } LIMIT 0", []


def compatible(a, b):
    return all(a[k] == b[k] for k in a.keys() & b.keys())


def apply(left, op, right):
    for row in left:
        joined = [row | r for r in right if compatible(row, r)]
        if op == "minus":
            # Compatibility without a shared variable never removes a mapping.
            if not any(row.keys() & r.keys() and compatible(row, r) for r in right):
                yield row
        elif op == "optional" and not joined:
            yield row
        else:
            require(op in ("optional", "join"), "unexpected operator")
            yield from joined


def questions():
    for label, values in BAGS.items():
        lhs = "VALUES ?x { " + " ".join(x or "UNDEF" for x in values) + " }"
        left = [dict(x=x) if x else {} for x in values]
        for name, body, right in operands():
            for op, keyword in (("join", ""), ("optional", "OPTIONAL "), ("minus", "MINUS ")):
                query = lhs + " " + keyword + "{ " + body + " }"
                names = ["x"] if op == "minus" else ["x", "y"] + (["z"] if "?z" in body else [])
                yield f"{label}/{op}/{name}", query, names, list(apply(left, op, right))
        # A filter at the root of OPTIONAL is tested after joining.
        main = f"{B} {P} ?y"
        for name, clause, accepts in (("bound", "BOUND(?x)", lambda r: "x" in r),
                                      ("equal", f"?x = {A}", lambda r: r.get("x") == A)):
            body = lhs + " OPTIONAL { " + main + " FILTER(" + clause + ") }"
            expected = [v for r in left for v in ([dict(y=C, **r), dict(y=D, **r)] if accepts(r) else [r])]
            yield f"{label}/condition/{name}", body, ["x", "y"], expected
        # EXISTS correlates bound variables. No complete value substitution
        # occurs for UNDEF, which is absent from the input mapping.
        for op, negative in (("exists", False), ("not-exists", True)):
            for name, fixed, node in (("a", A, U), ("e", E, K)):
                rhs = "NOT EXISTS" if negative else "EXISTS"
                body = lhs + " FILTER " + rhs + f" {{ ?x {Q} {node} }}"
                expected = [r for r in left if (r.get("x", fixed) == fixed) != negative]
                yield f"{label}/{op}/{name}", body, ["x"], expected


def packet():
    items = []
    for key, body, names, rows in questions():
        projection = " ".join("?" + name for name in names)
        query = "SELECT " + projection + " WHERE { " + body + " }"
        bindings = [{k: json_term(v) for k, v in row.items()} for row in rows]
        require(all(set(row) <= set(names) for row in bindings), "missing result variable")
        answer = dict(head=dict(vars=names), results=dict(bindings=bindings))
        items.append((key + "/bag", query, answer))
        query = "SELECT (COUNT(*) AS ?n) WHERE { " + body + " }"
        count = {"n": json_term(f'"{len(rows)}"^^<{INTEGER}>')}
        answer = dict(head=dict(vars=["n"]), results=dict(bindings=[count]))
        items.append((key + "/count", query, answer))
    require(len(items) == len({key for key, _, _ in items}), "duplicate label")
    require(len(items) == len({text for _, text, _ in items}), "duplicate query")
    return items


def expected(items):
    return [[k, digest(q.encode()), typed(canonical(b), False)] for k, q, b in items]


def manifest():
    items = packet()
    bags = [len(b["results"]["bindings"]) for k, _, b in items if k.endswith("/bag")]
    return dict(format="scope-compatibility-v1", graph_sha256=digest(GRAPH_BYTES), inputs=len(BAGS),
                operands=len(list(operands())), requests=len(items), expected_sha256=digest(canonical(expected(items))),
                select=len(bags), empty=bags.count(0), rows=sum(bags), max_rows=max(bags))


if __name__ == "__main__":
    import json

    print(json.dumps(manifest(), indent=2, sort_keys=True))
