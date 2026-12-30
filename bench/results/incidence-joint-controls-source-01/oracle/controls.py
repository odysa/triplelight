"""Fixed-predicate SPARQL 1.1 controls. All results are one nonnegative integer."""
from common import SCORE, predicate, require

EXTRA = ["q31", "bin62"]
DEGREES = {"balanced": "?d = ?e", "upper": "?d < ?e",
           "hubs": "?d >= 16 && ?e >= 16", "bin62": "?d = 6 && ?e = 2"}


def count(body):
    return "SELECT (COUNT(*) AS ?answer) WHERE { "+body+" }"


def leaves(p, i, j):
    return [f"?x {p} ?y"] + [f"?x {p} ?u{k}" for k in range(1, i+1)] + [
        f"?v{k} {p} ?y" for k in range(1, j+1)]


def joined(p):
    a = "{ SELECT ?x (COUNT(*) AS ?d) WHERE { ?x "+p+" ?a } GROUP BY ?x }"
    b = "{ SELECT ?y (COUNT(*) AS ?e) WHERE { ?b "+p+" ?y } GROUP BY ?y }"
    return f"?x {p} ?y . {a} {b}"


def query(iri, key):
    p = predicate(iri)
    require(key in SCORE + EXTRA, "unknown control")
    if key == "n":
        return count(f"?x {p} ?y")
    if key.startswith("q"):
        return count(" . ".join(leaves(p, int(key[1]), int(key[2]))))
    if key == "wedge":
        return count(" . ".join(leaves(p, 1, 1)) +
                     " . FILTER(!sameTerm(?u1, ?y) && !sameTerm(?v1, ?x))")
    body = joined(p)
    if key in DEGREES:
        return count(body + " FILTER("+DEGREES[key]+")")
    if key == "nnz":
        return count("{ SELECT DISTINCT ?d ?e WHERE { "+body+" } }")
    require(key == "maxprod", "missing control")
    # Seed zero explicitly. MAX over an empty bag would be an evaluation error.
    return ("SELECT (MAX(?weight) AS ?answer) WHERE { { "+body+
            " BIND((?d * ?e) AS ?weight) } UNION { BIND(0 AS ?weight) } }")


def counter_queries(iri):
    p = predicate(iri)
    wedge = " . ".join(leaves(p, 1, 1))
    contrast = (" FILTER(!sameTerm(?u1, ?y) && !sameTerm(?v1, ?x))")
    return {
        "self": count(f"?x {p} ?x"),
        "chain": count(f"?x {p} ?y . ?y {p} ?z"),
        "anchor": count(f"?x {p} <urn:j:a>"),
        "closed": count(wedge+f" . ?v1 {p} ?u1"+contrast),
        "distinct_ends": count("{ SELECT DISTINCT ?u1 ?v1 WHERE { "+wedge+" } }"),
        "mixed": count(f"?x <urn:j:seed> ?y . ?x {p} ?u . ?v {p} ?y"),
    }
