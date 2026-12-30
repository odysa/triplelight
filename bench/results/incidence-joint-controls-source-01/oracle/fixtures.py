"""Generate immutable tiny controls. Expected answers are Python integers, never engine runs."""
from common import SCORE, digest, lines, require
from controls import EXTRA, counter_queries, query
from examples import frames, graph, iri
from truth import enumerate_bindings, exclusions, histogram, margins, reduce_cells

CONTRASTS = {
    "loop": ("self", "chain", "anchor", "mixed"),
    "disjoint": ("self", "chain", "anchor", "mixed"),
    "cycle": ("closed", "distinct_ends"),
    "squares": ("closed", "distinct_ends"),
}


def answers():
    for name, relation in frames().items():
        reference = enumerate_bindings(relation)
        cells = histogram(relation)
        require(reduce_cells(cells) == reference, "different integer answers for "+name)
        yield name, relation, reference, cells


def controls():
    for name, relation, reference, _ in answers():
        keys = SCORE + EXTRA if name.startswith("switch_") else SCORE
        for key in keys:
            yield name+"."+key, "degree", query(iri(name), key), reference[key]
        if name in CONTRASTS:
            actual = exclusions(relation, frames()["seed"])
            queries = counter_queries(iri(name))
            for key in CONTRASTS[name]:
                yield name+"."+key, "counterexample", queries[key], actual[key]


def produce():
    score_rows, bins, triples, registry = [], [], [], []
    for frame, (name, relation, result, cells) in enumerate(answers()):
        if not relation:
            continue
        registry.append((frame, iri(name)))
        score_rows.append((frame, *(result[k] for k in SCORE)))
        bins.extend((frame, d, e, n) for (d, e), n in sorted(cells.items()))
        triples.extend((frame, iri(s), iri(o)) for s, o in sorted(relation))
    requests = list(controls())
    require(len({k for k, *_ in requests}) == len(requests), "duplicate case")
    return {
        "tiny.nt": graph(),
        "frames.tsv": lines(["frame", "predicate"], registry),
        "edges.tsv": lines(["frame", "subject", "object"], triples),
        "scores.tsv": lines(["frame", *SCORE], score_rows),
        "cells.tsv": lines(["frame", "d", "e", "edges"], bins),
        "queries.tsv": lines(["key", "scope", "sha256", "sparql"],
                             ((k, scope, digest(text.encode()), text) for k, scope, text, n in requests)),
        "answers.tsv": lines(["key", "answer"], ((k, n) for k, scope, text, n in requests)),
    }


def witnesses():
    data = frames()
    p, q = data["paired"], data["split"]
    require(margins(p) == margins(q) and histogram(p) != histogram(q), "marginal counterexample")
    require([enumerate_bindings(e)["q11"] for e in (p, q)] == [9, 8], "pair product")
    p, q = data["switch_a"], data["switch_b"]
    a, b = [enumerate_bindings(e) for e in (p, q)]
    require(margins(p) == margins(q) and histogram(p) != histogram(q)
            and all(a[k] == b[k] for k in SCORE)
            and (a["q31"], b["q31"], a["bin62"], b["bin62"]) == (7182, 7176, 1, 0),
            "finite difference switch")
    for a, b in (("loop", "disjoint"), ("cycle", "squares")):
        require(histogram(data[a]) == histogram(data[b]), "pair must be indistinguishable by H")
        x, y = [exclusions(data[k], data["seed"]) for k in (a, b)]
        require(all(x[k] != y[k] for k in CONTRASTS[a]), "collision witness "+a)
    require(margins(data["cycle"]) == margins(data["squares"]), "labeled degrees")
    require(len(graph().splitlines()) == 1 + sum(map(len, data.values())), "RDF duplicate")
    require(enumerate_bindings(data["skew"])["q21"] == 65 and
            enumerate_bindings(data["skew"])["q12"] == 63, "asymmetric control")
    require(reduce_cells(histogram(data["hub"]))["hubs"] == 1 and
            reduce_cells(histogram(data["near"]))["hubs"] == 0, "hub threshold")


def query_files():
    return {k+".rq": text.encode() for k, _, text, _ in controls()}
