"""Separate registration of paired two-cycles with controlled outgoing-arm membership."""
import argparse
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from suite import digest, iri, links, positive, require, wire

SIZE = 2 * 129
WORDS = ("alt", "overlap", "pure", "period3")


def labels(word, i):
    if word == "overlap":
        return "pq"
    left = word == "pure" or i % (2 if word == "alt" else 3) == 0
    return "p" if left else "q"


def prepare():
    triples = []
    cases = {}
    for word in WORDS:
        prefix = f"s-{word}-"
        vertices = [iri(prefix + f"{i:03d}") for i in range(SIZE)]
        arcs = {label: set() for label in "pq"}
        for i, x in enumerate(vertices):
            for label in labels(word, i):
                arcs[label].add((x, vertices[i ^ 1]))
        if word == "pure":
            # Resolve the other predicate without giving it a candidate subject.
            arcs["q"].add((iri(prefix + "800"), iri(prefix + "801")))
        joined = arcs["p"] | arcs["q"]
        subjects = {x for x, _ in joined}
        candidates = subjects & {y for _, y in joined}
        require(candidates == set(vertices) == positive(joined), "cycle truth")
        for label, relation in arcs.items():
            triples.extend(f"{x} {iri(prefix + label)} {y} .\n" for x, y in relation)
        for order, suffix in (("pq", ""), ("qp", "_swapped")):
            expr = links([prefix + label for label in order])
            query = "SELECT ?x WHERE { ?x " + expr + " ?x . } ORDER BY ?x"
            cases[word + suffix] = dict(query=query, order=True, expected=vertices,
                                        policy="on", group="sign", stats=dict(arms=2, candidates=SIZE, rows=SIZE))
    require(len(set(triples)) == len(triples) == 1291, "graph size")
    return "".join(sorted(triples)).encode("ascii"), cases


def verify(data):
    """Re-read serialized triples. Check every signed arc without using labels() or closure."""
    observed = {}
    for line in data.splitlines():
        x, p, y, stop = line.decode("ascii").split()
        require(stop == "." and (x, p) not in observed, "malformed or duplicate edge")
        observed[x, p] = y
    for word in WORDS:
        prefix = f"s-{word}-"
        for i in range(SIZE):
            expected = {"alt": ("p", "q")[i & 1], "pure": "p",
                        "period3": "pqq"[i % 3], "overlap": "pq"}[word]
            x = iri(prefix + f"{i:03d}")
            y = iri(prefix + f"{i + 1 if i % 2 == 0 else i - 1:03d}")
            for label in expected:
                require(observed.pop((x, iri(prefix + label)), None) == y, "signed arc")
    require(observed == {(iri("s-pure-800"), iri("s-pure-q")): iri("s-pure-801")}, "unexpected edge")


def export(root):
    """Standalone N-Triples and SPARQL 1.1 files for a separate reference run."""
    data, cases = prepare()
    verify(data)
    outputs = {"graph.nt": data, "cases.json": wire(cases)}
    for key, case in cases.items():
        outputs[key + ".rq"] = case["query"].encode("ascii")
    root.mkdir(mode=0o700)
    for key, body in outputs.items():
        with (root / key).open("xb") as out:
            out.write(body)
        print(digest(body), key)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    os.umask(0o077)
    export(parser.parse_args().out)
