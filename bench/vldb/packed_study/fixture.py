"""Regenerate the archived graph and check answers by enumerating its typed bindings."""
from collections import defaultdict
from hashlib import sha256
import json
from functools import lru_cache

N = 131072
NS = "urn:tail:"


def node(i):
    return f"{NS}x{i:012d}"


def graph(n, needles=False):
    for i in range(n):
        x = node(i)
        for predicate in ["all", "dense", "even" if i % 2 == 0 else "odd"]:
            yield x, predicate, NS + "yes"
        for predicate, stride in [("third", 3), ("skew", 23), ("sparse", 47), ("rarer", 53)]:
            if i % stride == 0:
                yield x, predicate, NS + "yes"
        if needles:
            if i % 1021 == 0:
                yield x, "needle", NS + "yes"
            if i <= (n - 1) // 1021:
                yield x, "cluster", NS + "yes"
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


def fingerprint(variables, bindings):
    digest = sha256(json.dumps(variables).encode())
    for row in bindings:
        digest.update(b"\n" + json.dumps(row, sort_keys=True, separators=(",", ":")).encode())
    return [len(bindings), digest.hexdigest()]


def literal(n):
    return {"type": "literal", "datatype": "http://www.w3.org/2001/XMLSchema#integer", "value": str(n)}


def uri(value):
    return {"type": "uri", "value": value}


def evaluate(text, columns, leaves):
    """Enumerate the bindings of these fixed shapes from the actual graph."""
    body = text.split("{ ")[1].split(" }")[0].split(" FILTER")[0]
    keys, varying = [], 0
    for pattern in body.split(" . "):
        _, predicate, obj = pattern.split()
        if predicate != ":leaf":
            keys.append(columns[predicate[1:]])
        elif obj == ":first":
            keys.append(columns["first"])
        elif obj == ":second":
            keys.append(columns["fourth"])
        else:
            varying += 1
    selected = sorted(set.intersection(*keys))
    if "SELECT ?x ?y" in text:
        pairs = []
        for x in selected:
            for y in sorted(leaves[x]):
                if "FILTER" in text and y == NS + "second":
                    continue
                # Each projected pair repeats once for every hidden witness.
                pairs.extend([[uri(x), uri(y)]] * (len(leaves[x]) if varying == 2 else 1))
        if "ORDER BY" in text:
            pairs = pairs[11:48]
        return fingerprint(["x", "y"], pairs)
    if varying and "DISTINCT" not in text:
        selected = [x for x in selected for _ in leaves[x]]
    if "COUNT(" in text:
        return fingerprint(["n"], [[literal(len(selected))]])
    return fingerprint(["x"], [[uri(x)] for x in selected])


@lru_cache(maxsize=4)
def ground_truth(n=N, needles=False, suite=()):
    # Cache only the resulting identities, never the graph or bindings.
    source = sha256()
    columns = defaultdict(set)
    leaves = defaultdict(list)
    rows = 0
    for s, p, o in graph(n, needles):
        source.update(f"<{s}> <{NS}{p}> <{o}> .\n".encode())
        rows += 1
        if p == "leaf":
            leaves[s].append(o)
            if o == NS + "first":
                columns["first"].add(s)
            if o == NS + "second":
                columns["fourth"].add(s)
        else:
            columns[p].add(o if p == "reverse" else s)
    answers = {name: (sha256(text.encode()).hexdigest(), evaluate(text, columns, leaves))
               for name, text in (suite or queries().items())}
    return source.hexdigest(), rows, answers
