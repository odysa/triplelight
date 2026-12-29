"""Fresh page commitments from full independently retained Jena answers and RDF products."""

import bisect
import csv
import importlib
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


def helpers():
    assert all(p.sha(p.PANEL / name) == h for name, h in HELPERS.items())
    sys.path.insert(0, str(p.PANEL))
    try:
        modules = []
        for name in HELPERS:
            module = importlib.import_module(name.removesuffix(".py"))
            assert Path(module.__file__).resolve() == p.PANEL / name
            modules.append(module)
        return modules
    finally:
        sys.path.pop(0)


truth, diagnostics = helpers()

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
        ("?g", "?a", "?h", "?b"),
        ("?g", "?a", "?x", "?b"),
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


FRESH = (
    ("Aghb", 31),
    ("aGHb", 31),
    ("ahBg", 257),
    ("bHaG", 257),
    ("Bgha", 511),
    ("AGHB", 63),
    ("AghB", 16),
    ("aHgB", 16),
    ("BHAG", 127),
    ("bGaH", 127),
    ("aHbg", 7),
    ("aGhb", 7),
)
CROSS = "aghb"
PROBES = [
    ("firstwide", "strideok", 0, 1),
    ("endwide", "fringeok", 12160, 3),
    ("pastwide", "fringelate", 12288, 32),
    ("partialwide", "foldlate", 8188, 9),
    ("lastwide", "denseok", 20351, 1),
    ("maxwide", "singleok", 6012, 4096),
    ("tiewide", "tightwide", 16300, 3),
    ("ninth", "strideok", 99, 13),
]


def draw(name, n, limit):
    """Uniform start for a complete window under a uniform hash model."""
    m = n - limit + 1
    assert m > 0
    nonce = 0
    while True:
        word = int(p.digest(f"rankrecovery339/v1/{name}/{nonce}".encode()), 16)
        if word < (2**256 // m) * m:
            return word % m
        nonce += 1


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


def rearrange(query, tuples, formula):
    """Uppercase means descending. Double-check comparison by stable raw-term sorts."""
    assert sorted(formula.lower()) == list("abgh")
    hidden = truth.parse(query).keys[2][0]
    labels = ("?g", "?a", hidden, "?b")
    positions = ["gahb".index(v.lower()) for v in formula]
    order = [
        f"DESC({labels[j]})" if v.isupper() else labels[j]
        for v, j in zip(formula, positions, strict=True)
    ]
    text = query.split(" ORDER BY ")[0] + " ORDER BY " + " ".join(order)
    q = truth.parse(text)
    assert q.columns == ("g", "a", "b")
    stable = list(tuples)
    for field, desc in reversed(q.keys):
        stable.sort(key=lambda row: row[labels.index(field)], reverse=desc)

    ranks = []
    for v, j in zip(formula, positions, strict=True):
        values = sorted({row[j] for row in tuples}, reverse=v.isupper())
        assert len(values) > 1
        ranks.append({value: i for i, value in enumerate(values)})
    directed = sorted(
        (tuple(book[row[j]] for j, book in zip(positions, ranks, strict=True)), row) for row in tuples
    )
    assert [t for _, t in directed] == stable
    keys = [k for k, _ in directed]
    rows = [(g, a, b) for g, a, h, b in stable]
    # A wrong implementation that dropped h or x before ordering.
    projected = [i for i, j in enumerate(positions) if j != 2]
    projected_sort = sorted(range(len(rows)), key=lambda i: tuple(keys[i][j] for j in projected))
    wrong = [rows[i] for i in projected_sort]
    return text, keys, rows, wrong


def explicit(graph, query, keys, stats):
    """Separate full BGP join and positive transitive closure. Recover the hidden field too."""
    q = truth.parse(query)
    q = truth.parse(query.replace("SELECT ?g ?a ?b", "SELECT ?g ?a " + q.keys[2][0] + " ?b"))
    rows, count = truth.answer(graph, q)
    assert count == int(stats["candidates"])
    assert rows == keys


def augmented_probe(query, graph):
    # Introduce one fresh binding per witness without changing output rows.
    # Nine BGP atoms exceed the factor bridge guard even though the page is legal.
    q = truth.parse(query)
    atom = q.atoms[-1]
    assert atom == ("?w", "urn:wt:st:height", "?h")
    assert all(len(values) == 1 for values in graph.forward[atom[1]].values())
    needle = " . ?x <urn:wt:st:p0>+ ?y"
    assert query.count(needle) == 1
    return query.replace(needle, " . ?w <urn:wt:st:height> ?other" + needle)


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
    rosters, crosses = {}, {}
    for name, query in requests.items():
        base = parents[name]
        keys = full_keys(graph, query)
        explicit(graph, query, keys, stats[name])
        raw = p.PARENT / "jena/answers" / (name + ".json")
        rows = list(jena_rows(raw.read_bytes(), ("g", "a", "b")))
        assert rows == [(g, a, b) for g, a, h, b in keys]
        assert len(rows) == int(base["rows"])
        size, sha = truth.commitment(rows, ("g", "a", "b"))
        assert sha == info["arq"]["verified"][name] == base["body_sha256"]
        assert size == int(base["body_bytes"])
        wrong = sorted(rows)
        assert next((i for i, v in enumerate(rows) if v != wrong[i]), -1) == int(
            stats[name]["first_wrong"]
        )
        bridge = json.loads(base["markers_T"])[0]
        assert bridge.startswith("BRIDGE190 Bits Few ")
        variants = {}
        for rule in ("gahb", CROSS, FRESH[p.BASES.index(name)][0]):
            text, codes, projected, unsound = rearrange(query, keys, rule)
            if rule == "gahb":
                assert text == query and rows == projected and unsound == wrong
            if rule == CROSS:
                # Stable regrouping of the full ARQ order agrees independently.
                assert projected == sorted(rows, key=lambda row: row[1])
                crosses[name] = dict(
                    first_wrong=next((i for i, v in enumerate(projected) if v != unsound[i]), -1)
                )
                assert (crosses[name]["first_wrong"] >= 0) == name.endswith("late")
            variants[rule] = (text, codes, projected, unsound)
        rosters[name] = (bridge, variants)

    for i, name in enumerate(p.BASES):
        bridge, variants = rosters[name]
        n = len(variants[CROSS][1])
        rule, width = FRESH[i]
        cases = [(k, "gahb", off, lim) for k, off, lim in windows(name, stats, n)]
        cases.append(("fresh-" + name, rule, draw(name, n, width), width))
        late = name.removesuffix("ok") + "late" if name.endswith("ok") else name
        crossing = crosses[late]["first_wrong"] if late in crosses else -1
        deep = n - 32 if crossing == -1 else min(n - 32, crossing - 15)
        assert deep >= 0
        cases.append(("cross-" + name, CROSS, deep, 32))
        cases.extend(
            ("probe-" + label, CROSS, off, lim) for label, base, off, lim in PROBES if name == base
        )
        for key, rule, offset, limit in cases:
            query, keys, rows, wrong = variants[rule]
            assert len(rows) == n
            start, end, histograms, interior = bounds(keys, offset, limit)
            if key in ("edge-tie", "probe-tiewide"):
                assert keys[start] == keys[end - 1] == keys[end]
            inner = int(stats[name]["inner" if rule == "gahb" else "outer"])
            if limit is None or not 1 <= limit <= 4096:
                route, markers = "inactive", []
            elif key == "probe-ninth":
                query = augmented_probe(query, graph)
                route, markers = "fallback", ["PAGE336 fallback"]
            else:
                route = "recover" if inner > 128 else "rank"
                mark = "PAGE339 recover" if route == "recover" else "PAGE336 rank"
                markers = [
                    bridge,
                    f"{mark} rows={n} inner={inner} first={start} "
                    f"output={end - start} histograms={histograms} interior={interior}",
                ]
            page = rows[start:end]
            body_bytes, body_sha256 = truth.commitment(page, ("g", "a", "b"))
            text = query + ("" if limit is None else f" LIMIT {limit}") + f" OFFSET {offset}"
            assert key not in refs
            refs[key] = dict(
                base=name,
                section=key.split("-")[0],
                query=text,
                start=offset,
                rule=rule,
                limit=limit,
                output_first=start,
                inner=inner,
                full=n,
                rows=end - start,
                body_bytes=body_bytes,
                body_sha256=body_sha256,
                markers=markers,
                route=route,
                histograms=histograms if route in ("rank", "recover") else None,
                interior=interior if route in ("rank", "recover") else None,
                hidden_sensitive=page != wrong[start:end],
            )
    assert len(refs) == p.TOTAL and sum(len(r["query"]) for r in refs.values()) < 64000
    # Matched-output control. The two leading sort lanes trade places.
    # This changes which side is inner without changing the page bytes.
    for name in p.BASES:
        u, v = refs["cross-" + name], refs["stress-" + name]
        assert all(
            u[k] == v[k]
            for k in ("full", "start", "rows", "body_bytes", "body_sha256", "hidden_sensitive")
        )
        assert u["inner"] > 128 and u["inner"] != v["inner"]
    for section in ("stress", "cross"):
        assert sum(r["hidden_sensitive"] for r in refs.values() if r["section"] == section) == 5
    for key in ("edge-tie", "probe-tiewide"):
        assert refs[key]["interior"] == 0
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
