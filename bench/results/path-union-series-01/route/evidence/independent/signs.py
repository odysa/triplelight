"""Paired-cycle adversary. Reconstruct both arc labels before solving each query."""

from predict import predict
from truth import Graph, iri, need, validate

FAMILIES = {"alt":("p","q"),"pure":("p",),"period3":("p","q","q"),"overlap":("pq",)}


def generate(profile):
    triples, cases = [], {}
    for word, pattern in FAMILIES.items():
        stem = "s-"+word+"-"
        ids = [iri(stem+f"{i:03d}") for i in range(258)]
        for pair,(a,b) in enumerate(zip(ids[::2],ids[1::2],strict=True)):
            for i,(x,y) in enumerate(((a,b),(b,a)),2*pair):
                for symbol in pattern[i%len(pattern)]:
                    triples.append(f"{x} {iri(stem+symbol)} {y} .\n")
        for suffix, order in (("","pq"),("_swapped","qp")):
            path = "|".join(iri(stem+symbol) for symbol in order)
            cases[word+suffix] = dict(query="SELECT ?x WHERE { ?x ("+path+")+ ?x . } ORDER BY ?x",
                                      order=True,expected=ids,policy="on",group="sign",
                                      stats=dict(arms=2,candidates=258,rows=258))
    triples.append(" ".join(iri("s-pure-"+s) for s in ("800","q","801"))+" .\n")
    raw = "".join(sorted(triples)).encode()
    validate(profile,raw,cases)
    return raw,cases


def solve(data,cases):
    graph = Graph(data)
    ranks = graph.ranks()
    answers, bounds = {}, {}
    for key, case in cases.items():
        family = key.removesuffix("_swapped")
        labels = ["s-"+family+"-"+c for c in ("qp" if key.endswith("_swapped") else "pq")]
        relations = [graph.edges[label] for label in labels]
        hits, n = graph.walk(relations)
        expected = sorted(graph.terms[i] for i in hits)
        need(n == len(hits) == 258 and expected == case["expected"], "pair cycles")
        answers[key] = expected
        bounds[key] = predict(ranks,relations,hits)
        # Closed form for adjacent pairs. A successor call on both vertices
        # of every pair is followed by one miss each, except in the last pair.
        # Only odd vertices with a first-arm arc stop at the requested key.
        left = {graph.terms[x] for x,_ in relations[0]}
        stops = len(left.intersection(expected[1::2]))
        need(bounds[key]["counters"]["T"]["edge_seeks"] == 2*(2*n-2)-stops, "pair seek bound")
    return answers,set(answers),bounds
