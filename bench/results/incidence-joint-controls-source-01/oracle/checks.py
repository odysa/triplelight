"""Small, deterministic checks with no corpus, graph files or database dependency."""
from itertools import permutations, product
from common import canonical, require
from controls import leaves, query
from census import summarize
from fixtures import witnesses
from judge import XSD_INTEGER, evaluate
from shapes import classify, parse, powers
from truth import enumerate_bindings, histogram, reduce_cells


def bag_count(atoms, edges):
    # Generic equality join. No degree index, histogram or leaf shortcut.
    mappings = [{}]
    for s, p, o in atoms:
        output = []
        for mu in mappings:
            for x, y in edges:
                row = dict(mu)
                if row.setdefault(s, x) == x and row.setdefault(o, y) == y:
                    output.append(row)
        mappings = output
    return len(mappings)


def graph_checks():
    pairs = tuple(product(range(3), repeat=2))
    for mask in range(512):
        relation = {pair for i, pair in enumerate(pairs) if (mask >> i) & 1}
        require(enumerate_bindings(relation) == reduce_cells(histogram(relation)), "3x3 graph")
    pairs = tuple(product(range(2), repeat=2))
    for mask in range(16):
        relation = {pair for i, pair in enumerate(pairs) if (mask >> i) & 1}
        scores = enumerate_bindings(relation)
        for name in ("n", "q11", "q12", "q21", "q22", "q31"):
            text = query("urn:j:p", name)
            body = text.removeprefix("SELECT (COUNT(*) AS ?answer) WHERE { ").removesuffix(" }")
            atoms, problem = parse(body)
            require(not problem and bag_count(atoms, relation) == scores[name], "explicit BGP bag")
            for order in (atoms, atoms[::-1]):
                for center in range(len(order)):
                    exponents = powers(order, center)
                    if exponents is not None:
                        require(exponents == ((0, 0) if name == "n" else (int(name[1]), int(name[2]))),
                                "wrong reconstructed exponents")


def shapes():
    def label(body):
        return classify(body.encode())
    for i, j in ((0,0), (1,0), (0,1), (2,0), (0,2), (1,1), (1,2), (2,1), (2,2)):
        for order in permutations(leaves("<urn:j:p>", i, j)):
            kind, _, center, windows = label(" . ".join(order))
            expected = "count_joint" if i*j else "count_star" if i+j else "count_edge"
            require(kind == expected and center[1:] == (i, j), "shape order")
            require(sum(counts["fresh_same"] for _, _, counts in windows) == i*j,
                    "all centered three-atom reductions")
    positive = " . ".join(leaves("<urn:j:p>", 1, 1))
    for bad in ("", "?x <urn:j:p> ?x", "?x <urn:j:p> <urn:j:a>",
                "?x <urn:j:p> ?y . ?y <urn:j:p> ?z", positive.replace("?v1", "?u1"),
                positive.replace("?u1", "?y"), positive.replace("<urn:j:p>", "<urn:j:t>", 1),
                positive+" . ?u1 <urn:j:p> ?v1"):
        require(label(bad)[2] is None, "unsafe count candidate")
    for bad in ("?x ?p ?y", "?x <urn:j:p>/<urn:j:p> ?o", "?x a ?y",
                "?x <urn:j:p> ?y ?a <urn:j:p> ?b", "{ "+positive+" }",
                "SELECT * WHERE { "+positive+" }", positive+" OPTIONAL { ?x <urn:j:p> ?z }",
                positive+" FILTER(?x=?y)", positive+" UNION { ?z <urn:j:p> ?w }",
                positive+" . .", positive + " . # comment", " ?x <relative> ?y",
                "?x <urn:j:p> ?y ; <urn:j:p> ?u", "?x <urn:j:p> ?y, ?u"):
        kind, atoms, center, windows = label(bad)
        require(kind.startswith("unsupported") and not atoms and center is None and not windows,
                "syntax admission")
    exact = positive.encode()
    report, tables = summarize([
        ("unit", "unit/1", exact),
        ("unit", "unit/2", exact + b" . ?u1 <urn:j:q> ?h"),
        ("unit", "unit/3", exact + b" . OPTIONAL { ?a <urn:j:p> ?z }"),
        ("unit", "unit/4", exact.replace(b"?u1", b"<urn:j:c>")),
        ("unit", "unit/5", exact.replace(b"<urn:j:p>", b"<urn:j:t>", 1)),
        ("unit", "unit/6", exact.replace(b"?u1", b"?v1")),
        ("unit", "unit/7", b"\xff")])
    require(report["queries"] == 7 and report["body_count_candidates"] == 1
            and report["original_answers"] == 0 and len(tables["cases.tsv"].splitlines()) == 8
            and report["derived_new_q11_predicates"] == 2, "disjoint census")
    require(all(report["overlapping_case_totals"]["all"][name] == 1
                for name in ("fresh_same", "fresh_same_shared_leaf", "same_anchor", "fresh_mixed",
                             "same_alias")), "contrast buckets")


def answers():
    term = dict(type="literal", value="7", datatype=XSD_INTEGER)
    result = dict(head={"vars": ["answer"]}, results={"bindings": [{"answer": term}]})
    data = canonical(result)
    require(evaluate(data, 7) == ("match", 7) and evaluate(data, 8) == ("mismatch", 7), "grade")
    for bad in (b"", b"{}", data.replace(b'"7"', b'"7.0"'),
                data.replace(b'"literal"', b'"uri"'), data.replace(b"integer", b"decimal"),
                data.replace(b'"head":', b'"head":{}, "head":')):
        require(evaluate(bad, 7)[0] == "invalid_result", "false positive grade")
    for bad in ("<urn:j:p>", "p", "urn:j:p> . ?x ?y ?z", "urn:j:p\n"):
        try:
            query(bad, "q11")
        except ValueError:
            continue
        raise ValueError("unsafe IRI")


def run():
    witnesses()
    shapes()
    graph_checks()
    answers()
