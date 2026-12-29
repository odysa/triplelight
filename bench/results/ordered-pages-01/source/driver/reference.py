"""Fresh page commitments from full independently retained Jena answers and RDF products."""
import bisect
import csv
import json
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import panel as p

# Only methods from these two frozen, pure generator modules are used.
HELPERS = {
    "truth.py": "63a845d7a44930a548f691956911d006ac25a5c9492a93ecaa086a9e2e3ef376",
    "diagnostics.py": "fd37fc8e1f2bd870f8c0adfc50729ee1249f52e573029e7e50884d0765742604",
}
assert all(p.sha(p.PANEL / name) == h for name, h in HELPERS.items())
sys.path.insert(0, str(p.PANEL))
import diagnostics
import truth

# Additional diagnostic-only controls. None means OFFSET without LIMIT.
EDGES = [
    ("one", "strideok", 0, 1),
    ("tie", "strideok", 1, 2),
    ("invert", "stridelate", 16068, 1),
    ("end", "fringeok", 12160, 32),
    ("past", "fringelate", 12288, 32),
    ("partial", "foldlate", 8189, 8),
    ("last", "denseok", 20351, 1),
    ("max", "singleok", 6012, 4096),
    ("inactive", "singleok", 6012, 4097),
    ("zero", "ridgeok", 0, 0),
    ("offset", "ridgelate", 16381, None),
    ("capacity", "tightwide", 16376, 2),
]


def random_start(name, n):
    """One unbiased complete 32-row page start, frozen before measurement."""
    m = n - 31
    nonce = 0
    while True:
        word = int(p.digest(f"rankpages338/v1/{name}/{nonce}".encode()), 16)
        if word < (2**256 // m) * m:
            return word % m
        nonce += 1


def unique(pairs):
    d = dict(pairs)
    assert len(d) == len(pairs), "duplicate JSON field"
    return d


def jena_rows(raw, columns):
    answer = json.loads(raw, object_pairs_hook=unique)
    assert set(answer) == {"head", "results"} and answer["head"] == {"vars": list(columns)}
    assert set(answer["results"]) == {"bindings"}
    rows = answer["results"]["bindings"]
    assert isinstance(rows, list)
    for row in rows:
        assert set(row) == set(columns)
        for value in row.values():
            assert set(value) == {"type", "value"} and value["type"] == "uri"
            assert value["value"].isascii() and value["value"].startswith("urn:")
        yield tuple(row[k]["value"] for k in columns)


def full_keys(graph, query):
    """Enumerate ordered complete-key occurrences. Keep every witness, including hidden h."""
    q = truth.parse(query)
    assert q.columns == ("g", "a", "b") and len(q.keys) == 4
    assert tuple(k for k, desc in q.keys if not desc) in (
        ("?g", "?a", "?h", "?b"), ("?g", "?a", "?x", "?b")
    )
    left, right, edges = diagnostics.factors(graph, q)
    terms = []
    for x, targets in edges.items():
        g, hidden = left[x]
        for y in targets:
            a, visible = right[y]
            for h, copies in hidden.items():
                for b, weight in visible.items():
                    terms.extend([(g, a, h, b)] * (copies * weight))
    return sorted(terms)


def bounds(keys, offset, limit):
    start = min(len(keys), offset)
    end = len(keys) if limit is None else min(len(keys), start + limit)
    if start == end:
        return start, end, 0, 0
    lo, hi = keys[start], keys[end - 1]
    scans = 4 + sum(lo[:k] != hi[:k] for k in range(1, 4))
    # Complete-key ties at both boundaries are resolved by multiplicities.
    inside = max(0, bisect.bisect_left(keys, hi) - bisect.bisect_right(keys, lo))
    assert 0 <= inside < end - start
    return start, end, scans, inside


def windows(name, stats, n):
    yield "random-" + name, random_start(name, n), 32
    late = name.removesuffix("ok") + "late" if name.endswith("ok") else name
    crossing = int(stats[late]["first_wrong"]) if late in stats else -1
    stress = n - 32 if crossing == -1 else min(n - 32, crossing - 15)
    assert 0 <= stress and stress != random_start(name, n)
    yield "stress-" + name, stress, 32
    for label, base, offset, limit in EDGES:
        if name == base:
            yield "edge-" + label, offset, limit


def table(path):
    with path.open(newline="") as f:
        return {row["name"]: row for row in csv.DictReader(f, delimiter="\t")}


def reference():
    root = p.PARENT
    # The public workflow uses a fresh guard replay with the same exact inputs.
    # The retained plan pin identifies the source of the historical reference ledger.
    receipt = p.KIT.parent / "history/provenance.json"
    assert p.sha(receipt) == "eefd4b9a29d2881679fddf820f6f378ad3bc48289fe43f91ed079174f21f4665"
    historical = p.load(receipt)
    assert historical["plan"] == "88fbd52411c363b4c4696c85dccffddb394df153a51e53f5af4cb9fa5098fdb3"
    p.equal(historical["helpers"], HELPERS)
    inputs = {name: p.inventory(root / name) for name in ("data", "jena", "store")}
    assert p.digest(p.canonical(inputs).encode()) == p.INPUT_PIN
    p.equal(inputs, historical["inputs"])
    if (root / "arq.exit").is_file():
        check, result = root / "arq.exit", root / "arq-grade.json"
    else:
        check, result = root / "plan/arq.exit", root / "plan/arq.stdout"
    assert p.load(check) == 0
    arq = json.loads(result.read_bytes(), object_pairs_hook=unique)
    p.equal(arq, historical["arq"])
    assert arq["ok"] is True and arq["matched"] == arq["cases"] == 12
    assert arq["protocol"] == "jena-5.4" and not arq["errors"] and not arq["failures"]
    assert arq["graph_sha256"] == inputs["data"]["graph.nt"]
    assert arq["requests_sha256"] == inputs["data"]["requests.tsv"]
    return historical


def generate():
    info = reference()
    data = p.PARENT / "data"
    graph = truth.Graph((data / "graph.nt").read_bytes())
    assert graph.count == 73976
    parents = table(data / "expected.tsv")
    stats = table(data / "diagnostics.tsv")
    requests = dict(line.split("\t") for line in (data / "requests.tsv").read_text().splitlines())
    assert list(parents) == list(requests) == p.BASES
    refs = {}
    for name, query in requests.items():
        base = parents[name]
        keys = full_keys(graph, query)
        raw = p.PARENT / "jena/answers" / (name + ".json")
        rows = list(jena_rows(raw.read_bytes(), ("g", "a", "b")))
        assert rows == [(g, a, b) for g, a, h, b in keys]
        assert len(rows) == int(base["rows"])
        size, sha = truth.commitment(rows, ("g", "a", "b"))
        assert sha == info["arq"]["verified"][name] == base["body_sha256"]
        assert size == int(base["body_bytes"])
        wrong = sorted(rows)
        assert next((i for i, v in enumerate(rows) if v != wrong[i]), -1) == int(stats[name]["first_wrong"])
        bridge = json.loads(base["markers_T"])[0]
        assert bridge.startswith("BRIDGE190 Bits Few ")
        for key, offset, limit in windows(name, stats, len(rows)):
            start, end, histograms, interior = bounds(keys, offset, limit)
            if key == "edge-tie":
                assert keys[start] == keys[end - 1] == keys[end]
            inner = int(stats[name]["inner"])
            if limit is None or not 1 <= limit <= 4096:
                route, markers = "inactive", []
            elif inner > 128:
                route, markers = "fallback", [bridge, "PAGE336 fallback"]
            else:
                route = "rank"
                markers = [bridge, f"PAGE336 rank rows={len(rows)} inner={inner} first={start} "
                            f"output={end-start} histograms={histograms} interior={interior}"]
            page = rows[start:end]
            body_bytes, body_sha256 = truth.commitment(page, ("g", "a", "b"))
            text = query + ("" if limit is None else f" LIMIT {limit}") + f" OFFSET {offset}"
            assert key not in refs
            refs[key] = dict(base=name, section=key.split("-")[0], query=text, start=offset,
                             limit=limit, output_first=start, inner=inner, full=len(rows), rows=end-start,
                             body_bytes=body_bytes, body_sha256=body_sha256, markers=markers,
                             route=route, histograms=histograms if route == "rank" else None,
                             interior=interior if route == "rank" else None,
                             hidden_sensitive=page != wrong[start:end])
    assert len(refs) == 36
    assert sum(r["hidden_sensitive"] for r in refs.values() if r["section"] == "stress") == 5
    assert refs["edge-tie"]["interior"] == 0
    assert refs["edge-invert"]["hidden_sensitive"]
    assert len(set(r["query"] for r in refs.values())) == len(refs)
    return info, refs


def prepare(run):
    run.mkdir()
    info, refs = generate()
    shutil.copytree(p.PARENT / "store", run / "store")
    p.equal(p.inventory(run / "store"), info["inputs"]["store"])
    data = run / "data"
    (data / "queries").mkdir(parents=True)
    for key, r in refs.items():
        (data / "queries" / (key + ".rq")).write_text(r["query"] + "\n")
    p.save(data / "cases.json", refs)
    p.save(data / "provenance.json", info)
    pin = p.digest(p.canonical(p.inventory(data)).encode())
    assert pin == p.DATA_PIN, pin
    print(pin)


if __name__ == "__main__":
    os.umask(0o077)
    command, target = sys.argv[1:]
    assert command == "prepare"
    prepare(Path(target))
