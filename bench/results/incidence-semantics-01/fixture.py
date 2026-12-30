"""Synthetic RDF graph and finite query-by-query oracle. No engine imports."""
from collections import Counter
from hashlib import sha256
from itertools import chain
import json

NS = "https://example.org/seg/"
XSD = "http://www.w3.org/2001/XMLSchema#"
PREFIX = f"PREFIX : <{NS}> PREFIX xsd: <{XSD}> "


def term(token):
    return token if token.startswith(("_:", '"')) else f"<{NS}{token}>"


def integer(n):
    return f'"{n}"^^<{XSD}integer>'


def graph():
    triples = [
        ("a", "p", "b"), ("a", "p", "c"), ("a", "p", "a"),
        ("b", "p", "c"), ("c", "p", "a"), ("c", "p", "d"),
        ("d", "p", "d"), ("e", "p", "_:left"), ("_:left", "p", "a"),
        ("_:right", "p", "f"), ("p", "p", "p"), ("q", "p", "b"),
        ("a", "q", "c"), ("c", "q", "b"), ("d", "q", "a"),
        ("a", "q", "_:right"), ("_:right", "q", "e"), ("f", "q", "e"),
        ("e", "q", "d"), ("b", "q", "q"), ("a", "r", "c"),
        ("b", "b", "b"), ("a", "a", "b"), ("ghost", "r", "e"),
        ("_:left", "r", "_:right"), ("b", "r", "_:left"),
        ("a", "lang", '"two"@en'), ("b", "lang", '"two"@fr'),
        ("_:right", "lang", '"été"@fr'), ("_:left", "lang", '"two"@en'),
    ]
    for s, label in [("a","a"), ("a","a!"), ("b","ab"), ("c","z"), ("c",""),
                     ("d","alpha"), ("_:left","é"), ("e","beta"), ("f","a")]:
        triples.append((s, "label", f'"{label}"'))
    for s, n in [("a",2), ("b","02"), ("b",10), ("c",-2), ("d",11), ("e",0)]:
        triples.append((s, "score", integer(n)))
    for s, date in [("a","2025-05-01"), ("b","2024-02-29"), ("c","2024-03-01"), ("d","2023-10-17")]:
        triples.append((s, "date", f'"{date}"^^<{XSD}date>'))
    for suffix in ["a", "a!", "a0", "aa", "b", "é"]:
        triples.append(("spelling", "iri", suffix))
    # Many zeros between interleaved positive posting lists and at EOF.
    matches = {0:"k0", 1:"k1", 80:"k0", 99:"k1", 100:"k0", 121:"k1"}
    triples += [(f"u{i:03}", "outer", matches.get(i, "gap")) for i in range(160)]
    triples += [("x", "inner", "k0"), ("x", "inner", "k1"), ("y", "inner", "k0")]
    # Deliberate duplicates and a deterministic non-PSO input order.
    triples += [triples[0], triples[7], triples[26], triples[-1]]
    return [tuple(map(term, row)) for row in triples[::2] + triples[1::2][::-1]]


def closure(edges):
    result = set(edges)
    while True:
        extra = {(x, z) for x, y in result for a, z in edges if a == y} - result
        if not extra:
            return result
        result |= extra


def suite():
    source = graph()
    triples = sorted(set(source))
    cases = {}

    def add(name, cols, text, rows, kind="bag"):
        cols = cols.split()
        rows = [tuple(row) for row in rows]
        assert name not in cases and len(cols) == len(set(cols))
        assert all(len(row) == len(cols) and all(c and not any(x in c for x in "\t\r\n")
                                               for c in row) for row in rows)
        if kind == "bag":
            rows.sort()
        cases[name] = (kind, cols, PREFIX + text, rows)

    def edges(p):
        return [(a, b) for a, r, b in triples if r == term(p)]

    p, q, r = map(edges, ("p", "q", "r"))
    a, c, d = map(term, ("a", "c", "d"))
    add("all", "s p o", "SELECT ?s ?p ?o WHERE { ?s ?p ?o }", triples)
    add("predicate_last", "p", "SELECT ?p { :a ?p :c }",
        [(v,) for u, v, w in triples if (u,w)==(a,c)])
    for tag, pattern, projection, test in [
        ("same_so", "?s ?p ?s", "?s ?p", lambda x,y,z: x == z),
        ("same_sp", "?s ?s ?p", "?s ?p", lambda x,y,z: x == y),
        ("same_po", "?s ?p ?p", "?s ?p", lambda x,y,z: y == z),
    ]:
        add(tag, "s p", f"SELECT {projection} {{ {pattern} }}",
            [(s, o if tag=="same_sp" else pred) for s,pred,o in triples if test(s,pred,o)])
    add("all_equal", "s", "SELECT ?s { ?s ?s ?s }", [(s,) for s,pred,o in triples if s==pred==o])
    add("variable_predicate", "a k p", "SELECT ?a ?k ?p { ?a ?p ?k . ?k ?p :d }",
        [(x,y,pred) for x,pred,y in triples if (y,pred,d) in triples])
    chain_pq = [(x,y,z) for x,y in p for u,z in q if u==y]
    add("chain", "s k t", "SELECT ?s ?k ?t { ?s :p ?k . ?k :q ?t }", chain_pq)
    add("cycle", "s k t", "SELECT ?s ?k ?t { ?s :p ?k . ?k :q ?t . ?t :p ?s }",
        [(x,y,z) for x,y,z in chain_pq if (z,x) in p])
    add("self_pair", "s k", "SELECT ?s ?k { ?s :p ?k . ?t :p ?k }",
        [(x,y) for x,y in p for _,z in p if z==y])
    add("outgoing", "k b c", "SELECT ?k ?b ?c { ?k :p ?b . ?k :q ?c }",
        [(x,y,z) for x,y in p for a0,z in q if x==a0])
    add("sparse", "x k y", "SELECT ?x ?k ?y { ?x :outer ?k . ?y :inner ?k }",
        [(x,k,y) for x,k in edges("outer") for y,o in edges("inner") if k==o])
    add("absent", "s t", "SELECT ?s ?t { ?s :ghost ?k . ?t :p ?k }", [])
    add("blanks", "s o", "SELECT ?s ?o { ?s :r ?o FILTER(isBlank(?s) || isBlank(?o)) }",
        [(x,y) for x,y in r if x.startswith("_:") or y.startswith("_:")])
    add("left_join", "s t", "SELECT ?s ?t { ?s :p ?k OPTIONAL { ?k :r ?t } }",
        [(x,z) for x,y in p for z in ([z for b,z in r if b==y] or ["-"])])
    add("minus", "x", "SELECT ?x { ?x :p ?y MINUS { ?x :q ?z } }",
        [(x,) for x,_ in p if x not in {s for s,_ in q}])
    add("union", "x y", "SELECT ?x ?y { { ?x :p ?y } UNION { ?x :q ?y } }", p + q)
    add("distinct", "x", "SELECT DISTINCT ?x { ?s :p ?x }", {(y,) for _,y in p})
    add("multi_values", "x y", "SELECT ?x ?y { VALUES ?x { :a :b :a } ?x :p ?y }",
        [(x,y) for val in [a,term("b"),a] for x,y in p if x == val])
    for tag, path, relation in [("positive",":p+",p), ("either","(:p|:q)+",p+q)]:
        reach = closure(relation)
        add(tag, "s o", f"SELECT ?s ?o {{ ?s {path} ?o }}", reach)
        add(tag+"_same", "s", f"SELECT ?s {{ ?s {path} ?s }}", [(x,) for x,y in reach if x==y])
    add("star", "x", "SELECT ?x { :f :p* ?x }", [(term("f"),)])
    add("reverse", "x", "SELECT ?x { :d ^:p+ ?x }", [(x,) for x,y in closure(p) if y==d])
    add("lex", "s v", 'SELECT ?s ?v { ?s :label ?v FILTER(?v >= "a" && ?v < "z") }',
        [(x,v) for x,v in edges("label") if "a" <= v[1:-1] < "z"])
    add("dates", "s d", 'SELECT ?s ?d { ?s :date ?d FILTER(?d >= "2024-02-29"^^xsd:date && ?d < "2025-05-01"^^xsd:date) }',
        [(x,v) for x,v in edges("date") if "2024-02-29" <= v.split('"')[1] < "2025-05-01"])
    add("language", "s v", 'SELECT ?s ?v { ?s :lang ?v FILTER(LANG(?v)="fr") }',
        [(x,v) for x,v in edges("lang") if v.endswith("@fr")])
    add("iri_order", "o", "SELECT ?o { :spelling :iri ?o } ORDER BY ?o",
        [(v,) for _,v in sorted(edges("iri"), key=lambda row:row[1][1:-1])], "sequence")
    add("literal_order", "o", "SELECT ?o { ?s :label ?o } ORDER BY ?o",
        [(v,) for _,v in sorted(edges("label"), key=lambda row:row[1][1:-1])], "sequence")
    scores = edges("score")
    add("numeric", "s n", "SELECT ?s ?n { ?s :score ?n FILTER(?n >= 2 && ?n < 11) }",
        [(x,n) for x,n in scores if 2 <= int(n.split('"')[1]) < 11])
    add("same_term", "s", 'SELECT ?s { ?s :score ?v FILTER(sameTerm(?v, "2"^^xsd:integer)) }',
        [(x,) for x,n in scores if n == integer(2)])
    add("count", "n", "SELECT (COUNT(*) AS ?n) { ?s ?p ?o }", [(integer(len(triples)),)])
    add("count_empty", "n", "SELECT (COUNT(*) AS ?n) { ?s :ghost ?o }", [(integer(0),)])
    counts = Counter(v for _,v,_ in triples)
    add("group", "p n", "SELECT ?p (COUNT(?o) AS ?n) { ?s ?p ?o } GROUP BY ?p",
        [(v,integer(n)) for v,n in counts.items()])
    add("distinct_group", "p n", "SELECT ?p (COUNT(DISTINCT ?o) AS ?n) { ?s ?p ?o } GROUP BY ?p",
        [(v,integer(len({o for _,k,o in triples if k==v}))) for v in counts])
    add("count_join", "n", "SELECT (COUNT(*) AS ?n) { ?s :p ?k . ?k :q ?o }",
        [(integer(len(chain_pq)),)])
    add("ask_cycle", "ask", "ASK { :a :p+ :a }", [("true",)], "ask")
    add("ask_absent", "ask", "ASK { :ghost :q :a }", [("false",)], "ask")
    assert all(rows or name=="absent" for name, (_,_,_,rows) in cases.items())
    return source, triples, cases


def payloads():
    source, triples, cases = suite()
    files = {
        "input.nt": "".join(" ".join(row)+" .\n" for row in source),
        "graph.tsv": "".join("\t".join(row)+"\n" for row in triples),
    }
    lines = []
    for name,(kind,cols,query,rows) in cases.items():
        lines.append("\t".join([name,kind,",".join(cols),str(len(rows)),query]))
        lines.extend("\t".join(row) for row in rows)
    files["oracle.tsv"] = "\n".join(lines)+"\n"
    return {k:v.encode() for k,v in files.items()}


def record():
    source, triples, cases = suite()
    return {
        "source_rows": len(source), "graph_rows": len(triples),
        "terms": len(set(chain.from_iterable(triples))),
        "predicates": len({p for _,p,_ in triples}),
        "case_rows": {name: len(rows) for name, (_,_,_,rows) in cases.items()},
        "inputs": {name: sha256(data).hexdigest() for name,data in payloads().items()},
    }


if __name__ == "__main__":
    print(json.dumps(record(), sort_keys=True, indent=2))
