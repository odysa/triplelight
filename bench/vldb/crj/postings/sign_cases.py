"""Signed first-occurrence order specified by a planted SPARQL VALUES bag."""
from argparse import Namespace
import json
from pathlib import Path
import sys

CASES = {
    "alternating": (1, -1)*2048,
    "clustered": (1,)*2048 + (-1,)*2048,
    "yes-first": (3072,) + (-1,)*1024,
    "no-first": (-3072,) + (1,)*1024,
    "late": (-1,)*1024 + (3072,),
    "tight": (1365, -1706, -1024),
    "tie": (2048, -1024, -1024),
    "all": (1,)*4096,
    "none": (-1,)*4096,
}


def fixture():
    graph = "".join(f"<urn:a:{i}> <urn:p> <urn:t:{i}> .\n<urn:b:{i}> <urn:p> <urn:dead> .\n"
                    for i in range(max(map(len, CASES.values()))))
    pool = {}
    for case, weights in CASES.items():
        bag = "".join(f"({'a' if w > 0 else 'b'}:{i} t:{i}) " * abs(w) for i, w in enumerate(weights))
        query = ("PREFIX a: <urn:a:> PREFIX b: <urn:b:> PREFIX t: <urn:t:> "
                 f"SELECT ?x ?y WHERE {{ VALUES (?x ?y) {{ {bag} }} ?x <urn:p>+ ?y . }}")
        pool[case] = Namespace(query=query.encode(), variables={"x", "y"})
    return graph.encode(), pool


def signatures():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "wdbench"))
    from run import canonical

    expected = {}
    for case, weights in CASES.items():
        bindings = []
        for i, w in enumerate(weights):
            if w > 0:
                bindings.extend([dict(x=dict(type="uri", value=f"urn:a:{i}"),
                                      y=dict(type="uri", value=f"urn:t:{i}"))]*w)
        wire = dict(head=dict(vars=["x", "y"]), results=dict(bindings=bindings))
        expected[case] = canonical(json.dumps(wire).encode(), False)
    return expected
