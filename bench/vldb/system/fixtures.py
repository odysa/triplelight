"""Deterministic POS/PSO fixtures and graph-derived SPARQL result bags."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import repeat
import json
from pathlib import Path
import sys

sys.path.insert(1, str(Path(__file__).resolve().parents[1]))
from layout_oracle import iri, number, signature


TRAIN_FAMILIES = ("clustered", "interleaved", "sparse", "dense", "skew", "overlap", "disjoint")
HELD_FAMILIES = ("braid",)
EDGE = "urn:edge"
S = "?s <urn:a> <urn:A> . ?s <urn:b> <urn:B> . ?s <urn:c> <urn:C> ."
T = "?t <urn:d> <urn:D> ."
LEFT = "?s <urn:left> ?l ."
RIGHT = "?t <urn:right> ?r ."


def _digest(data):
    return sha256(data).hexdigest()


def _id(role, i):
    return f"urn:tl:{role}:{i:012}"


def _source(i):
    return _id("s", i)


def _target(i, overlap):
    return _source(i) if overlap and i % 4 == 0 else _id("t", i)


def _masks(family, i, bits):
    if family == "dense":
        return True, True, True, True
    if family == "sparse":
        return i % 2 == 0, i % 4 < 2, i % 16 < 4, i % 8 == 0
    if family == "braid" and i:
        return tuple(x < bound for x, bound in zip(bits[:4], (219, 171, 151, 163)))
    return i % 8 != 1, i % 8 != 2, i % 8 != 3, i % 5 != 2


def _triples(family, size, salt):
    """Keep the same labelled query graph under clustered/interleaved noise."""
    unseen = family == "braid"
    overlap = family == "overlap"
    bins = defaultdict(list)
    width = {"dense": 32, "sparse": 4}.get(family, 8)
    for i in range(size):
        bits = sha256(salt + b"/" + str(i).encode()).digest() if unseen else b""
        source, target = _source(i), _target(i, overlap)
        filler = _id("z", i)
        noise = source if family == "interleaved" else filler
        yield filler, "urn:label", "urn:filler"
        a, b, c, d = _masks(family, i, bits)
        for key, present in zip("abc", (a, b, c)):
            if present:
                obj = "urn:" + key.upper()
                yield source, "urn:" + key, obj
                yield noise, "urn:noise-" + key, obj
        if d:
            yield target, "urn:d", "urn:D"
        left = 1 + (bits[4] % 4 if unseen else i % 3)
        right = 1 + (bits[5] % 3 if unseen else i % 2)
        for k in range(left):
            yield source, "urn:left", _id("l", k)
        for k in range(right):
            yield target, "urn:right", _id("r", k)
        for k in range(1 + (i % 4 == 0)):
            yield source, "urn:star", _id("w", k)

        # An overlapping endpoint can appear only in unary facts. Its
        # zero-hop answer must survive even though it has no edge record.
        if overlap and i % 8 == 4:
            continue
        group = i // width
        if unseen:
            group = int.from_bytes(bits[6:10], "big") % max(1, size // 13)
        if family == "skew":
            group = 0
        hub = _id("h", group)
        yield source, EDGE, hub
        yield noise, "urn:noise-edge", hub
        if family == "skew":
            if i < 8:
                bins[group].append(target)
            if i == 0:
                yield source, EDGE, "urn:wide"
            yield "urn:wide", EDGE, target
        else:
            bins[group].append(target)
        # Keep the wide and two-route graphs from becoming a single
        # quadratic strongly connected component via many back edges.
        back_edge = i == 1 or (i % 7 == 1 and family not in ("skew", "braid"))
        if family != "disjoint" and back_edge:
            yield target, EDGE, source
        if unseen:
            # A second, independently routed hub changes the graph class,
            # in addition to changing the lexical order within each route.
            strand = int.from_bytes(bits[10:14], "big") % max(1, size // 9)
            yield source, EDGE, _id("strand", strand)
            yield _id("strand", (strand + 1) % max(1, size // 9)), EDGE, target

    for group, targets in sorted(bins.items()):
        hub = _id("dead" if family == "disjoint" else "h", group)
        via = _id("m", group)
        yield hub, EDGE, via
        for target in targets:
            # Two paths to the same endpoint still produce one path match.
            yield hub, EDGE, target
            yield via, EDGE, target


class _Oracle:
    """Read the emitted RDF and compute unweighted closure before joining witnesses."""

    def __init__(self, graph):
        facts = defaultdict(set)
        self.forward, self.reverse = defaultdict(set), defaultdict(set)
        self.degree = defaultdict(Counter)
        self.triples = 0
        previous = None
        with graph.open() as stream:
            for line in stream:
                s, p, o, dot = line.split()
                if dot != "." or not all(x.startswith("<urn:") and x.endswith(">") for x in (s, p, o)):
                    raise ValueError("invalid fixture triple")
                row = s, p, o = s[1:-1], p[1:-1], o[1:-1]
                if previous is not None and row <= previous:
                    raise ValueError("fixture rows must be sorted and unique")
                previous = row
                self.triples += 1
                if p == EDGE:
                    self.forward[s].add(o)
                    self.reverse[o].add(s)
                elif p in ("urn:left", "urn:right", "urn:star"):
                    self.degree[p][s] += 1
                else:
                    facts[p, o].add(s)
        self.sources = sorted(set.intersection(*(facts["urn:" + k, "urn:" + k.upper()] for k in "abc")))
        self.targets = facts["urn:d", "urn:D"]

    def _hits(self, source, inverse):
        adj = self.reverse if inverse else self.forward
        reached = {source} if inverse else set()
        stack = list(adj.get(source, ()))
        while stack:
            node = stack.pop()
            if node not in reached:
                reached.add(node)
                stack.extend(adj.get(node, ()))
        return sorted(reached.intersection(self.targets))

    def _solutions(self, kind, result):
        for source in self.sources:
            left = self.degree["urn:left"][source]
            if kind in ("star", "intersection"):
                multiplicity = left * self.degree["urn:star"][source] if kind == "star" else 1
                result["positive_distinct"] += int(multiplicity > 0)
                yield from repeat([iri(source)], multiplicity)
                continue
            for target in self._hits(source, kind == "inverse"):
                count = left * self.degree["urn:right"][target] if kind == "weighted" else 1
                result["positive_distinct"] += int(count > 0)
                yield from repeat([iri(source), iri(target)], count)

    def answers(self, kind):
        path = kind not in ("intersection", "star")
        left = sum(self.degree["urn:left"][s] for s in self.sources)
        right = sum(self.degree["urn:right"][t] for t in self.targets)
        sources, targets = len(self.sources), len(self.targets) if path else 0
        product = sources * targets if path else sources
        result = dict(sources=sources, targets=targets, pairs=product, left_witnesses=left,
                      right_witnesses=right if path else 0, positive_distinct=0,
                      rows=left * right if kind == "weighted" else product)
        variables = ["s", "t"] if path else ["s"]
        typed = signature(variables, self._solutions(kind, result))
        result["expected_count"] = typed[0]
        if kind == "star":
            result["right_witnesses"] = sum(self.degree["urn:star"][s] for s in self.sources)
            result["rows"] = typed[0]
        return variables, typed, result


def _cases(oracle, folder):
    for kind, body in [
        ("intersection", S),
        ("star", f"{S} {LEFT} ?s <urn:star> ?r ."),
        ("path", f"{S} {T} ?s <urn:edge>+ ?t ."),
        ("weighted", f"{S} {T} {LEFT} {RIGHT} ?s <urn:edge>+ ?t ."),
        ("inverse", f"{S} {T} ?s ^<urn:edge>* ?t ."),
    ]:
        names, answers, result = oracle.answers(kind)
        for aggregate in (True, False):
            if kind == "star" and not aggregate:
                continue
            variables = ["count"] if aggregate else names
            projection = "(COUNT(*) AS ?count)" if aggregate else " ".join("?" + x for x in names)
            query = f"SELECT {projection} WHERE {{ {body} }}".encode()
            key = kind + ("-count" if aggregate else "-select")
            (folder / f"{key}.rq").write_bytes(query)
            typed = signature(variables, [[number("integer", str(answers[0]))]]) if aggregate else answers
            yield dict(id=key, query_sha256=_digest(query), variables=variables, typed=typed,
                       ordered=typed, aggregate=aggregate, inverse=kind == "inverse",
                       plus=kind in ("path", "weighted"), **result)


def generate(root, family, size, split="train", salt=None):
    if type(size) is not int or size < 1:
        raise ValueError("size must be a positive integer")
    if split == "train" and family in TRAIN_FAMILIES and salt is None:
        seed = b""
    elif split == "held" and family in HELD_FAMILIES and isinstance(salt, str) and salt:
        seed = salt.encode()
    else:
        raise ValueError("training uses unsalted training families, held evaluation requires a new family and salt")
    root = Path(root)
    root.mkdir()
    folder = root / "queries"
    folder.mkdir()
    graph = root / "graph.nt"
    digest = sha256()
    with graph.open("xb") as out:
        for s, p, o in sorted(set(_triples(family, size, seed))):
            record = f"<{s}> <{p}> <{o}> .\n".encode()
            out.write(record)
            digest.update(record)
    oracle = _Oracle(graph)
    cases = list(_cases(oracle, folder))
    for case in cases:
        case.update(family=family, n=size)
    weighted = next(x for x in cases if x["id"] == "weighted-count")
    demand = dict(sources=weighted["sources"], targets=weighted["targets"], product=weighted["pairs"],
                  left_witnesses=weighted["left_witnesses"], right_witnesses=weighted["right_witnesses"],
                  weighted_product=weighted["rows"], positive_distinct=weighted["positive_distinct"],
                  weighted_count=weighted["expected_count"])
    result = dict(format="system-fixtures-v1", split=split, family=family, size=size, demand=demand,
                  salt_sha256=_digest(seed) if seed else None, predicate=EDGE,
                  graph_sha256=digest.hexdigest(), triples=oracle.triples,
                  edge_count=sum(map(len, oracle.forward.values())),
                  overlap=len(oracle.targets.intersection(oracle.sources)), cases=cases)
    (root / "manifest.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("family", choices=TRAIN_FAMILIES + HELD_FAMILIES)
    parser.add_argument("size", type=int)
    parser.add_argument("--split", choices=("train", "held"), default="train")
    parser.add_argument("--salt-file", type=Path)
    args = parser.parse_args()
    token = args.salt_file.read_text().strip() if args.salt_file else None
    manifest = generate(args.root, args.family, args.size, args.split, token)
    print(manifest["triples"], manifest["graph_sha256"])
