"""Graph-derived answers for the expensive joins. No SPARQL evaluation."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

from answers import XSD, bag
from prepare import OX, digest, require


DC = "http://purl.org/dc/elements/1.1/"
TERMS = "http://purl.org/dc/terms/"
FOAF = "http://xmlns.com/foaf/0.1/"
BENCH = "http://localhost/vocabulary/bench/"
RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
SUBCLASS = "http://www.w3.org/2000/01/rdf-schema#subClassOf"
JOURNAL = "http://swrc.ontoware.org/ontology#journal"


def journals(names):
    """Hash the same sorted, ground typed bag as answers.bag in bounded chunks."""
    groups = defaultdict(set)
    for journal, authors in names.items():
        for author in authors:
            groups[author].add(journal)
    terms = {s: json.dumps(("literal", s, XSD + "string"), separators=(",", ":")).encode() for s in groups}
    hasher = sha256(b'[["name1","name2"],[')
    count = 0
    for first in sorted(groups):
        larger = {s for j in groups[first] for s in names[j] if first < s}
        if larger and count:
            hasher.update(b",")
        block = [b"[" + terms[first] + b"," + terms[s] + b"]" for s in sorted(larger)]
        hasher.update(b",".join(block))
        count += len(block)
    hasher.update(b"],[]]")
    return dict(variables=["name1", "name2"], rows=count, blank_nodes=0, sha256=hasher.hexdigest())


def term(node):
    import pyoxigraph as ox
    if isinstance(node, ox.Literal):
        return dict(type="literal", value=node.value, datatype=node.datatype.value)
    kind = "uri" if isinstance(node, ox.NamedNode) else "bnode"
    return dict(type=kind, value=node.value)


class Graph:
    def __init__(self, turtle):
        import pyoxigraph as ox
        require(ox.__version__ == OX, "wrong parser")

        def stream():
            return ox.parse(path=turtle, format=ox.RdfFormat.TURTLE, rename_blank_nodes=False)

        self.fields = {key: defaultdict(set) for key in (
            RDF + "type", SUBCLASS, DC + "creator", DC + "title", FOAF + "name",
            TERMS + "references", TERMS + "issued", JOURNAL)}
        for quad in stream():
            key = quad.predicate.value
            if key in self.fields:
                if key in (FOAF + "name", DC + "title"):
                    require(quad.object.datatype.value == XSD + "string", "unexpected text type")
                if key == TERMS + "issued":
                    require(quad.object.datatype.value == XSD + "integer", "unexpected year type")
                self.fields[key][quad.subject].add(quad.object)
        types = self.fields[RDF + "type"]
        self.article = {s for s, t in types.items() if ox.NamedNode(BENCH + "Article") in t}
        self.inproc = {s for s, t in types.items() if ox.NamedNode(BENCH + "Inproceedings") in t}
        eligible = {s for s, t in self.fields[SUBCLASS].items() if ox.NamedNode(FOAF + "Document") in t}
        self.docs = {s: t & eligible for s, t in types.items() if t & eligible}
        bags = {b for entries in self.fields[TERMS + "references"].values() for b in entries}
        self.members = defaultdict(set)
        for quad in stream():
            if quad.subject in bags and quad.object in self.docs:
                self.members[quad.subject].add(quad.object)
        self.names = self.fields[FOAF + "name"]
        self.people = self.fields[DC + "creator"]

    def pairs(self):
        groups = defaultdict(set)
        for doc in self.article:
            authors = {n.value for who in self.people[doc] for n in self.names[who]}
            for journal in self.fields[JOURNAL][doc]:
                groups[journal].update(authors)
        return journals(groups)

    def overlap(self, by_name):
        others = {who for doc in self.inproc for who in self.people[doc]}
        labels = {n for who in others for n in self.names[who]}
        first = {who for doc in self.article for who in self.people[doc]}
        rows = [{"person": term(who), "name": term(n)} for who in first for n in self.names[who]
                if (n in labels if by_name else who in others)]
        return bag(["name", "person"], rows)

    def earliest(self):
        issued = self.fields[TERMS + "issued"]
        minima = {}
        for doc in self.docs:
            for year in issued[doc]:
                for who in self.people[doc]:
                    minima[who] = min(minima.get(who, int(year.value)), int(year.value))
        rows = [dict(yr=term(year), name=term(n), document=term(doc))
                for doc in self.docs for _ in self.docs[doc] for year in issued[doc]
                for who in self.people[doc] if int(year.value) == minima[who] for n in self.names[who]]
        return bag(["document", "name", "yr"], rows)

    def nested(self):
        # Mandatory incoming references admit arbitrary source documents.
        # The inner and outer anti-joins each require typed sources.
        edges = self.fields[TERMS + "references"]

        def targets(sources):
            return {d for s in sources for b in edges.get(s, ()) for d in self.members[b]}

        candidates = targets(edges)
        rejected = targets(self.docs.keys() - targets(self.docs))
        titles = {t for d in candidates - rejected for t in self.fields[DC + "title"][d]}
        return bag(["title"], [dict(title=term(t)) for t in titles])

    def answers(self):
        common = self.overlap(True)
        return dict(q4=self.pairs(), q5a=common, q5b=self.overlap(False), q6=self.earliest(),
                    q7=self.nested(), q12a=dict(boolean=bool(common["rows"])))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scale", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    source = args.scale / "graph.ttl"
    results = dict(ttl=digest(source), parser=OX, answers=Graph(source).answers())
    with args.output.open("x") as out:
        print(json.dumps(results, sort_keys=True), file=out)
