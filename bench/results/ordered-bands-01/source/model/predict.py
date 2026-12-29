"""Reconstruct the two factors and ordered projection of the shared synthetic graph."""

from collections import Counter, defaultdict
from csv import DictReader
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import json
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from model import run


def checked(path, expected):
    with path.open("rb") as f:
        digest = sha256()
        for block in iter(lambda: f.read(65536), b""):
            digest.update(block)
    assert digest.hexdigest() == expected, path
    return path


def table(path):
    with path.open(encoding="ascii") as f:
        yield from DictReader(f, delimiter="\t")


def component(path, ns):
    rel = defaultdict(lambda: defaultdict(list))
    prefix = "<" + ns
    with path.open(encoding="ascii") as f:
        for line in f:
            if not line.startswith(prefix):
                continue
            a, p, b, dot = line.split()
            assert p.startswith(prefix) and b.startswith(prefix) and dot == "."
            rel[p[len(prefix) : -1]][a[1:-1]].append(b[1:-1])
    for pairs in rel.values():
        for group in pairs.values():
            assert len(group) == len(set(group))
    return rel


def factorize(rel, ns, query):
    """Independent reconstruction for only these seven fixture grammars."""

    def one(col, key):
        (value,) = rel[col][key]
        return value

    start, inverse, pred, end = re.search(
        r"(\?[xy]) (\^?)<" + re.escape(ns) + r"(p[01])>\+ (\?[xy])", query
    ).groups()
    assert start != end and one("kind", ns + "k") == ns + "scope"
    reverse = (start == "?y") ^ bool(inverse)
    edges = {(a, b) for a, neighbors in rel[pred].items() for b in neighbors}
    if reverse:
        edges = {(b, a) for a, b in edges}
    left, right, names = {}, {}, set()
    for x in rel["left"][ns + "k"]:
        g = one("group", x)
        notes = rel["note"].get(x, [])
        if query.endswith("ORDER BY ?g ?a ?x ?b"):
            hs = [x] * len(notes)
        elif x in rel["height"]:
            hs = rel["height"][x] * max(1, len(notes))
        else:
            hs = [one("height", w) for w in notes]
        assert hs
        names.add(g)
        names.update(hs)
        left[x] = [(g, "", h, "") for h in hs]
    for y in rel["right"][ns + "k"]:
        a = one("tier", y)
        proofs = rel["proof"].get(y, [])
        if y in rel["value"]:
            bs = rel["value"][y] * max(1, len(proofs))
        else:
            bs = [one("value", proof) for proof in proofs]
        assert bs
        names.add(a)
        names.update(bs)
        right[y] = [("", a, "", b) for b in bs]
    assert set(left) == {x for x, _ in edges} and set(right) == {y for _, y in edges}
    # Disjoint path terminals give no walk of length two.
    assert set(left).isdisjoint(right)
    vals = [""] + sorted(names, reverse=True)
    codes = {name: i for i, name in enumerate(vals)}
    for side in [left, right]:
        for key, words in side.items():
            side[key] = [tuple(codes[x] for x in word) for word in words]
    return left, right, edges, vals


def commitment(answer, values):
    digest = sha256()
    total = 0

    def write(data):
        nonlocal total
        digest.update(data)
        total += len(data)

    @lru_cache(256)
    def binding(row):
        record = {
            key: {"type": "uri", "value": values[i]} for key, i in zip(["g", "a", "b"], row, strict=True)
        }
        return json.dumps(record, separators=(",", ":")).encode("ascii")

    write(b'{"head":{"vars":["g","a","b"]},"results":{"bindings":[')
    for i, row in enumerate(answer):
        if i:
            write(b",")
        write(binding(row))
    write(b"]}}")
    return total, digest.hexdigest()


def panel(data):
    graph = checked(data / "graph.nt", "7c22e69811998338f7673df0135922398ef8c60b5cbe22d26845c4753d6f8777")
    requests = checked(
        data / "requests.tsv", "22ff2403b6e5549b46774c9f1b4db65dd80e9f1b708820a285d11bf3345d6e81"
    )
    expected = checked(
        data / "expected.tsv", "af81fcfe0870e9fd5991de894b620c0c3109ddfdccb8888ad4ce1cd63e0b864c"
    )
    diagnostic = checked(
        data / "diagnostics.tsv", "22f0eff3feae78a84a895d3b5995dac1e53b700cd39fb62072729b7197192577"
    )
    checks = {r["name"]: r for r in table(expected)}
    stats = {r["name"]: r for r in table(diagnostic)}
    assert len(checks) == len(stats) == 12
    columns = [
        "rows",
        "matches",
        "encoded",
        "outer",
        "inner",
        "distinct",
        "leaders",
        "direct",
        "queued",
        "buckets",
        "peak_live",
        "runs",
        "mixed",
        "bins",
        "capacity",
    ]
    print("case", *columns, "body_sha256", sep="\t")
    previous, total = None, Counter()
    for line in requests.read_text().splitlines():
        name, query = line.split("\t")
        expected = checks.pop(name)
        info = stats.pop(name)
        ns = re.search(r"<([^>]+:)kind>", query)[1]
        if ns != previous:
            previous = ns
            graph_slice = component(graph, ns)
        left, right, hits, vals = factorize(graph_slice, ns, query)
        answer, counters = run(left, right, hits, [False] * 4, [0, 1, 3])
        counters["matches"] = len(hits)
        counters["encoded"] = counters["outer"] + counters["inner"]
        for field in ["rows", "matches", "encoded", "outer", "inner", "distinct"]:
            assert counters[field] == int(info[field]), (name, field)
        assert len(answer) == int(expected["rows"])
        size, digest = commitment(answer, vals)
        assert digest == expected["body_sha256"] and size == int(expected["body_bytes"]), name
        assert counters["capacity"] == int(expected["category"] == "capacity")
        print(name, *(counters[k] for k in columns), digest, sep="\t")
        total[expected["cohort"]] += counters["rows"]
    assert not checks and not stats and total == {"primary": 89721, "secondary": 89856}
