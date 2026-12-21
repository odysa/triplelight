"""Independently expand a tiny native endpoint-factor fixture and audit path COUNT."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from .first_cut import optimum
from .rectangle_checks import validate
from .reserve import MAX
from .walks import Snapshot, term


def _id(value, domain):
    if term(value) == 0 or value not in domain:
        raise ValueError("unknown or nonpositive dictionary ID")
    return value


def _bindings(component, triples, dictionary):
    root = "?" + component["root"]
    patterns = component["patterns"]
    names = set()
    groups = []
    for s, p, t in patterns:
        _id(p, dictionary)
        variables = set()
        for item in (s, t):
            if type(item) is str and item.startswith("?") and len(item) > 1:
                variables.add(item)
            else:
                _id(item, dictionary)
        names.update(variables)
        groups.append(variables)
    reachable = {root}
    while groups:
        touching = [group for group in groups if reachable & group]
        if not touching:
            raise ValueError("component is disconnected")
        groups = [group for group in groups if not group & reachable]
        reachable.update(*touching)
    if root not in names:
        raise ValueError("unbound endpoint")

    # Expand the entire bag one triple pattern at a time. No endpoint-key
    # aggregation occurs until after all mappings have been constructed.
    bag = [{}]
    for pattern in patterns:
        joined = []
        for earlier in bag:
            for triple in triples:
                row = earlier.copy()
                for slot, value in zip(pattern, triple, strict=True):
                    if type(slot) is str:
                        if row.setdefault(slot, value) != value:
                            break
                    elif slot != value:
                        break
                else:
                    joined.append(row)
        bag = joined
    roots = [row[root] for row in bag]
    expected = [list(item) for item in sorted(Counter(roots).items())]
    for key, weight in component["entries"]:
        _id(key, dictionary)
        if type(weight) is not int or not 1 <= weight <= MAX:
            raise ValueError("invalid native weight")
    mass = component["mass"]
    if type(mass) is not int or not 0 <= mass < 1 << 128:
        raise ValueError("invalid native mass")
    if expected != component["entries"] or len(roots) != mass:
        raise ValueError("native entries differ from explicit BGP evaluation")
    return names, roots


def evaluate(data):
    dictionary = {}
    for key, value in data["dictionary"].items():
        index = term(int(key))
        if not index or key != str(index) or type(value) is not str:
            raise ValueError("invalid fixture dictionary")
        dictionary[index] = value
    if len(set(dictionary.values())) != len(dictionary):
        raise ValueError("duplicate native terms")
    triples = [tuple(_id(v, dictionary) for v in row) for row in data["triples"]]
    if len(set(triples)) != len(triples):
        raise ValueError("RDF graphs are sets")
    left, right = data["source"], data["target"]
    variables, a = _bindings(left, triples, dictionary)
    others, b = _bindings(right, triples, dictionary)
    if variables & others:
        raise ValueError("cross-axis variables")
    edge = _id(data["edge"], dictionary)
    graph = Snapshot({v for s, _, t in triples for v in (s, t)},
                     [(s, t) for s, p, t in triples if p == edge])
    entries = left["entries"], right["entries"]
    details = []
    for inverse in (False, True):
        for plus in (True, False):
            closure = graph.closure(set(a), plus, inverse)
            expected = sum(t in closure[s] for s in a for t in b)
            costs = {}
            for model in ("direct", "first", "meeting"):
                args = dict(plus=plus, inverse=inverse, model=model)
                cost, brute, runs = validate(graph, *entries, **args)
                if any(result.count != expected for result in runs.values()):
                    raise ArithmeticError("ordered product differs from the unfactored bag")
                contact = optimum(graph, *entries, **args)
                if contact is not None and (contact.count != expected or contact.optimum != cost):
                    raise ArithmeticError("wrong first-contact answer")
                costs[model] = dict(optimum=cost, enumerated=brute, first_contact=contact is not None,
                                    events={f"{a}_{b}": r.events for (a, b), r in runs.items()})
            details.append(dict(plus=plus, inverse=inverse, count=expected, models=costs))
    return dict(terms=len(dictionary), triples=len(triples), factors=list(map(len, entries)),
                mass=[len(a), len(b)], tests=details)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    source = parser.parse_args().fixture.read_bytes()
    result = dict(sha256=hashlib.sha256(source).hexdigest(), **evaluate(json.loads(source)))
    print(json.dumps(result, sort_keys=True, indent=2))
