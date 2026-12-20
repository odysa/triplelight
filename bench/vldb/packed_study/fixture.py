"""Regenerate the archived graph and check answers by enumerating its typed bindings."""
from collections import defaultdict
from hashlib import sha256
import json
from functools import lru_cache

N = 131072
NS = "urn:tail:"


def node(i):
    return f"{NS}x{i:012d}"


def graph(n):
    for i in range(n):
        x = node(i)
        for predicate in ["all", "dense", "even" if i % 2 == 0 else "odd"]:
            yield x, predicate, NS + "yes"
        for predicate, stride in [("third", 3), ("skew", 23), ("sparse", 47), ("rarer", 53)]:
            if i % stride == 0:
                yield x, predicate, NS + "yes"
        if i < 37:
            yield x, "tiny", NS + "yes"
        if (i * 104729 + 13) % 131 < 63:
            yield x, "holes", NS + "yes"
        if i % 5 == 0:
            yield NS + "origin", "reverse", x
        yield x, "leaf", NS + "first"
        if i % 4 == 0:
            yield x, "leaf", NS + "second"


def queries():
    def query(names, select="(COUNT(*) AS ?n)", leaf=None):
        extra = {"reverse": ":origin :reverse ?x", "fourth": "?x :leaf :second"}
        patterns = [extra.get(p, f"?x :{p} :yes") for p in names.split()]
        if leaf:
            patterns.append(f"?x :leaf {leaf}")
        body = " . ".join(patterns)
        return f"PREFIX : <{NS}>\nSELECT {select} WHERE {{ {body} }}\n"

    return {
        "01-dense": query("all dense"),
        "02-holes": query("even holes"),
        "03-strided": query("even third"),
        "04-disjoint": query("even odd"),
        "05-three": query("even third reverse"),
        "06-repeated": query("even even"),
        "07-leaf": query("even third", leaf="?y"),
        "08-hidden": query("even third", leaf="[]"),
        "09-distinct-count": query("even third", "(COUNT(DISTINCT ?x) AS ?n)", "?y"),
        "10-emit": query("even third", "?x"),
        "11-bag": query("even third", "?x", "?y"),
        "12-distinct": query("even third", "DISTINCT ?x", "?y"),
        "13-sparse": query("all sparse"),
        "14-skew": query("all skew"),
        "15-tiny": query("even tiny"),
        "16-sparse-pair": query("sparse rarer"),
        "17-mixed": query("sparse fourth"),
        "18-sparse-three": query("sparse rarer fourth"),
        "19-skew-sparse": query("skew rarer"),
    }


def fingerprint(variable, bindings):
    digest = sha256(json.dumps([variable]).encode())
    rows = sorted(json.dumps([term], sort_keys=True, separators=(",", ":")).encode() for term in bindings)
    for row in rows:
        digest.update(b"\n" + row)
    return [len(rows), digest.hexdigest()]


def literal(n):
    return {"type": "literal", "datatype": "http://www.w3.org/2001/XMLSchema#integer", "value": str(n)}


@lru_cache(maxsize=1)
def ground_truth():
    # Replay the original generator above. Derive answers by matching
    # relations instead of using the original closed-form stride counts.
    source = sha256()
    columns = defaultdict(set)
    leaf = defaultdict(int)
    rows = 0
    for s, p, o in graph(N):
        source.update(f"<{s}> <{NS}{p}> <{o}> .\n".encode())
        rows += 1
        if p == "leaf":
            leaf[s] += 1
            if o == NS+"second":
                columns["fourth"].add(s)
        else:
            columns[p].add(o if p == "reverse" else s)
    answers = {}
    for name, text in queries().items():
        terms = text.split("{ ")[1].split(" }")[0].split(" . ")
        keys = []
        varying = False
        for pattern in terms:
            s, p, o = pattern.split()
            if p == ":leaf":
                if o == ":second":
                    keys.append(columns["fourth"])
                else:
                    varying = True
            else:
                keys.append(columns[p[1:]])
        selected = set.intersection(*keys)
        bag = [x for x in selected for _ in range(leaf[x] if varying else 1)]
        if "DISTINCT" in text:
            bag = set(bag)
        if "COUNT(" in text:
            answer = fingerprint("n", [literal(len(bag))])
        else:
            answer = fingerprint("x", ({"type": "uri", "value": x} for x in bag))
        answers[name] = (sha256(text.encode()).hexdigest(), answer)
    return source.hexdigest(), rows, answers
