"""Public reduction and validation for the independent path answer check."""

from hashlib import sha256
import json
import re

from peeling import require

ROWS = {"T": 235, "A": 30, "B": 46, "D": 204}
ORDER = "ABDT"
MASKS = dict(zip(ORDER, (2, 4, 8, 3), strict=True))
PRIOR = "e5f7fb9a7ae7df7f50739005d308b29226d85c667a3788215f9dd3c2fc881114"
TYPED = "c95a96c24b6ee223150a4f3d470f8831ec687da88d2ac85973ae7aa29eae36e3"
SHARED = 33580954
TRIPLES = 1253567798
MIB = 2**20


def sha(data):
    return sha256(data).hexdigest()


def exact(path, size=2*MIB, pin=None):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= size, "file envelope")
    data = path.read_bytes()
    require(len(data) <= size and (pin is None or sha(data) == pin), "file digest")
    return data


def encode(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def parse(raw):
    def fields(pairs):
        require(len(dict(pairs)) == len(pairs), "duplicate key")
        return dict(pairs)

    def reject(_):
        raise ValueError("invalid constant")

    return json.loads(raw.decode("utf-8"), object_pairs_hook=fields, parse_constant=reject)


def prior(folder):
    meta = parse(exact(folder / "evidence.json", pin=PRIOR))
    counts = "case\trows\n" + "".join(f"{k}\t{n}\n" for k, n in ROWS.items())
    require(exact(folder / "answers.tsv") == counts.encode("ascii") and
            exact(folder / "answers.sha256") == (TYPED + "\n").encode("ascii") and
            meta["oracle"]["typed_commitment"] == TYPED and meta["trial"]["graph"]["triples"] == TRIPLES,
            "reference commitment")
    return meta


def eligibility(vertices, edges, rows, labels):
    require(all(type(x) is int for x in (vertices, edges, rows, labels)), "integer graph counts")
    require(0 <= rows <= vertices <= 100000 and vertices <= edges <= min(250000, labels*vertices**2),
            "residual dimensions")
    if rows < vertices:
        # Every non-returning survivor needs two distinct cyclic endpoints.
        # With exactly one edge per retained vertex the graph is a permutation.
        require(rows >= 2 and edges >= vertices+1, "impossible cycle surplus")


def summary(cases, removed, source_occurrences):
    require([case["case"] for case in cases] == list(ORDER), "case order")
    require(set(removed) == {"source", "sink", "isolated"} and
            all(type(x) is int and x >= 0 for x in removed.values()), "deletion counters")
    vertices = edges = rows = 0
    for case in cases:
        require(case.keys() == {"case", "vertices", "edges", "rows"}, "case fields")
        alias = case["case"]
        require(case["rows"] == ROWS[alias], "unexpected answer count")
        eligibility(case["vertices"], case["edges"], case["rows"], MASKS[alias].bit_count())
        vertices += case["vertices"]
        edges += case["edges"]
        rows += case["rows"]
    require(all(cases[0][k] <= cases[-1][k] for k in ("vertices", "edges", "rows")), "subset containment")
    require(vertices + sum(removed.values()) == 4 * SHARED, "deletion accounting")
    require(type(source_occurrences) is int and edges <= source_occurrences <= 2*TRIPLES and
            edges + removed["source"] + removed["sink"] <= source_occurrences, "edge accounting")
    return dict(returning=rows, survivors=vertices, nonreturning=vertices-rows, residual_triples=edges,
                removed=4*SHARED-vertices, removed_triples=source_occurrences-edges)


def check(result):
    require(result.keys() == {"schema", "cases", "deletions", "shared_edge_uses", "totals", "sealed_history",
                              "typed", "qualification"} and result["schema"] == "diagonal-trim-1", "schema")
    totals = summary(result["cases"], result["deletions"], result["shared_edge_uses"])
    require(encode(result["totals"]) == encode(totals), "public totals")
    require(re.fullmatch("[0-9a-f]{64}", result["sealed_history"]) and result["typed"] == TYPED,
            "aggregate commitments")
    require(encode(result["qualification"]) == encode(dict(engine="Apache Jena ARQ 5.4.0", processes=4,
            strict=True, graph_warnings=0, complete=4, reference_matches=4, independent_matches=4)),
            "answer scope")
