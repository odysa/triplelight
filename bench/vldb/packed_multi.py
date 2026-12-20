"""Nested, disjoint and mixed-direction intervals over the --needles fixture."""

import hashlib
import json
from math import lcm

from run_queries import canonical


# Existing two- and three-list cases prime all target tails. They have
# independently checked answers and participate in each comparison arm.
PRIME = ("01-dense", "03-strided", "04-disjoint", "05-three",
         "16-sparse-pair", "17-mixed", "19-skew-sparse")


def suite(n, namespace, node, gap):
    def count(value):
        row = {"n": {"type": "literal", "datatype": "http://www.w3.org/2001/XMLSchema#integer",
                     "value": str(value)}}
        return canonical(json.dumps({"head": {"vars": ["n"]}, "results": {"bindings": [row]}}), False)

    def emitted(step):
        result = hashlib.sha256(json.dumps(["x"]).encode())
        for i in range(0, n, step):
            row = [{"type": "uri", "value": node(i)}]
            result.update(b"\n" + json.dumps(row, sort_keys=True, separators=(",", ":")).encode())
        return [(n - 1) // step + 1, result.hexdigest()]

    def multiples(*steps):
        return (n - 1) // lcm(*steps) + 1

    cases = [
        ("25-cluster", "cluster even third", count((multiples(gap) - 1) // 6 + 1)),
        ("26-scatter", "needle even third", count(multiples(gap, 2, 3))),
        ("27-parity", "sparse rarer odd even", count(0)),
        ("28-repeated", "sparse sparse all", count(multiples(47))),
        ("29-reverse", "sparse fourth all reverse", count(multiples(47, 4, 5))),
        ("30-early-empty", "needle even odd all", count(0)),
        ("31-reorder", "sparse sparse even all", count(multiples(47, 2))),
        ("32-late-empty", "sparse sparse even odd all", count(0)),
        ("33-heavy", "skew all odd sparse", count(multiples(23, 47) - multiples(23, 47, 2))),
        ("34-eight", "sparse sparse fourth third reverse even dense all", count(multiples(47, 4, 3, 5))),
        ("35-emit", "sparse reverse fourth all", emitted(lcm(47, 4, 5))),
    ]
    extra = {"reverse": ":origin :reverse ?x", "fourth": "?x :leaf :second"}
    queries, answers = [], {}
    for name, memberships, answer in cases:
        body = " . ".join(extra.get(p, f"?x :{p} :yes") for p in memberships.split())
        select = "?x" if name == "35-emit" else "(COUNT(*) AS ?n)"
        queries.append((name, f"PREFIX : <{namespace}>\nSELECT {select} WHERE {{ {body} }}\n"))
        answers[name] = answer
    return queries, answers
