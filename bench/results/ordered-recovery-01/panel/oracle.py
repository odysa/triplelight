"""Expand witness bags independently of the page implementation and the acquisition scorer."""
from collections import Counter
import csv
import hashlib
import itertools
import json
from pathlib import Path
import runpy


if not __debug__:
    raise RuntimeError("Assertions required. Remove -O and -OO.")

ROOT = Path(__file__).resolve().parent
MEASUREMENTS = ROOT
GUARDED = ROOT.parent.parent / "ordered-groups-05/guarded/source"
GUARDED_PIN = "88bf9e8c276e034a50b9b2c2614b76d33d6a5d57d9bfaae22dfc73a7dfb41aeb"
BASES = ("strideok stridelate fringeok fringelate singleok tightwide "
         "ridgeok ridgelate foldok foldlate denseok denselate").split()
COLUMNS = ("g", "a", "b")
# Diagnostic fixtures are part of the design, not statistical observations.
EDGES = [
    ("one", "strideok", 0, 1), ("tie", "strideok", 1, 2),
    ("invert", "stridelate", 16068, 1), ("end", "fringeok", 12160, 32),
    ("past", "fringelate", 12288, 32), ("partial", "foldlate", 8189, 8),
    ("last", "denseok", 20351, 1), ("max", "singleok", 6012, 4096),
    ("inactive", "singleok", 6012, 4097), ("zero", "ridgeok", 0, 0),
    ("offset", "ridgelate", 16381, None), ("capacity", "tightwide", 16376, 2),
]


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def pack(value):
    return (canonical(value) + "\n").encode()


def verify_manifest(directory, pin, manifest="SHA256SUMS"):
    raw = (directory / manifest).read_bytes()
    assert digest(raw) == pin, directory.name
    seen = set()
    for line in raw.decode("ascii").splitlines():
        expected, name = line.split("  ", 1)
        assert name not in seen and not Path(name).is_absolute() and ".." not in Path(name).parts
        seen.add(name)
        path = directory / name
        assert not path.is_symlink() and digest(path.read_bytes()) == expected, name
    return seen


def read_table(path):
    with path.open(encoding="utf-8", newline="") as f:
        table = list(csv.DictReader(f, delimiter="\t"))
    by_name = {r["name"]: r for r in table}
    assert set(by_name) == set(BASES) and len(table) == len(BASES)
    return by_name


def parent(source, index):
    listed = verify_manifest(source, GUARDED_PIN)
    assert {p.name for p in source.glob("*.py")} <= listed
    prov = json.loads((MEASUREMENTS / "provenance.json").read_bytes())
    assert digest(canonical(prov["inputs"]).encode()) == index["input_pin"]
    data, arq = prov["inputs"]["data"], prov["arq"]
    assert arq["ok"] is True and not arq["errors"] and not arq["failures"]
    assert arq["cases"] == arq["matched"] == len(arq["verified"]) == 12
    assert arq["protocol"] == "jena-5.4"
    for name in ("requests.tsv", "expected.tsv", "diagnostics.tsv", "manifest.json"):
        assert digest((source / "data" / name).read_bytes()) == data[name]
    assert data["requests.tsv"] == arq["requests_sha256"]
    # Reuse authenticated ASCII formatting and primitive graph operations, never scores.
    helpers = runpy.run_path(str(source / "verify.py"))
    import diagnostics
    import fixtures
    import truth
    assert Path(truth.__file__).parent == Path(fixtures.__file__).parent == source
    rdf = fixtures.graph_bytes()
    assert digest(rdf) == data["graph.nt"] == arq["graph_sha256"]
    graph = truth.Graph(rdf)
    assert graph.count == 73976
    return prov, graph, truth, diagnostics, helpers["jena_body"]


# Order letters name the four complete-key positions, upper case descends.
FRESH = dict(zip(BASES, [
    ("Aghb", 31), ("aGHb", 31), ("ahBg", 257), ("bHaG", 257),
    ("Bgha", 511), ("AGHB", 63), ("AghB", 16), ("aHgB", 16),
    ("BHAG", 127), ("bGaH", 127), ("aHbg", 7), ("aGhb", 7),
], strict=True))
PROBES = [
    ("firstwide", "strideok", 0, 1), ("endwide", "fringeok", 12160, 3),
    ("pastwide", "fringelate", 12288, 32), ("partialwide", "foldlate", 8188, 9),
    ("lastwide", "denseok", 20351, 1), ("maxwide", "singleok", 6012, 4096),
    ("tiewide", "tightwide", 16300, 3), ("ninth", "strideok", 99, 13),
]


def products(graph, truth, diagnostics, query, stats):
    """Compare two independent bag constructions, retaining the hidden key."""
    q = truth.parse(query)
    assert q.columns == COLUMNS and not any(desc for _, desc in q.keys)
    labels = tuple(k for k, _ in q.keys)
    assert labels in (("?g", "?a", "?h", "?b"), ("?g", "?a", "?x", "?b"))
    # Explicit BGP enumeration, one positive-reachability test per candidate.
    expanded = "SELECT " + " ".join(labels) + " WHERE " + query.split(" WHERE ")[1]
    keys, candidates = truth.answer(graph, truth.parse(expanded))
    # Independently count witnesses by endpoint. On this graph family the
    # disjoint terminal sets certify that the relation already is its closure.
    left, right, edges = diagnostics.factors(graph, q)
    sizes = [sum(bag.total() for _, bag in side.values()) for side in (left, right)]
    assert sizes == [int(stats["outer"]), int(stats["inner"])]
    assert candidates == sizes[0] * sizes[1] == int(stats["candidates"])
    factored = Counter()
    for x, ys in edges.items():
        g, hidden = left[x]
        for y in ys:
            a, visible = right[y]
            for h, b in itertools.product(hidden, visible):
                factored[g, a, h, b] += hidden[h] * visible[b]
    assert keys == sorted(factored.elements())
    return keys, labels, sizes


def draw(seed, name, n, width):
    count = n - width + 1
    assert count > 0
    for nonce in itertools.count():
        h = int(digest(f"{seed}/v1/{name}/{nonce}".encode()), 16)
        if h < 2**256 - 2**256 % count:
            return h % count


def windows(name, n, mismatch):
    late = name.removesuffix("ok") + "late" if name.endswith("ok") else name

    def stress(rule):
        pivot = mismatch.get((late, rule), -1)
        return n - 32 if pivot < 0 else min(n - 32, pivot - 15)

    yield "random-" + name, "gahb", draw("rankpages338", name, n, 32), 32
    yield "stress-" + name, "gahb", stress("gahb"), 32
    yield "cross-" + name, "aghb", stress("aghb"), 32
    rule, width = FRESH[name]
    yield "fresh-" + name, rule, draw("rankrecovery339", name, n, width), width
    for tag, rule, controls in (("edge-", "gahb", EDGES), ("probe-", "aghb", PROBES)):
        for label, base, offset, limit in controls:
            if base == name:
                yield tag + label, rule, offset, limit


def directed(query, keys, labels, rule):
    """Check signed ordinal sorting against stable, directed ASCII term sorts."""
    assert sorted(rule.lower()) == list("abgh")
    fields = ["gahb".index(k) for k in rule.lower()]
    pieces = [f"DESC({labels[i]})" if k.isupper() else labels[i] for k, i in zip(rule, fields, strict=True)]
    text = query.split(" ORDER BY ")[0] + " ORDER BY " + " ".join(pieces)
    catalogs, stable = [], keys[:]
    for k, i in reversed(list(zip(rule, fields, strict=True))):
        stable.sort(key=lambda t: t[i], reverse=k.isupper())
        values = sorted({t[i] for t in keys})
        sign = -1 if k.isupper() else 1
        catalogs.insert(0, {v: sign*j for j, v in enumerate(values)})
    ranks = [tuple(catalogs[j][t[i]] for j, i in enumerate(fields)) for t in keys]
    order = sorted(range(len(keys)), key=ranks.__getitem__)
    assert [keys[j] for j in order] == stable
    hidden = fields.index(2)
    partial = sorted(range(len(keys)), key=lambda j: ranks[j][:hidden] + ranks[j][hidden+1:])

    def project(indices):
        return [(keys[i][0], keys[i][1], keys[i][3]) for i in indices]

    return text, [ranks[i] for i in order], project(order), project(partial)


def page(graph, truth, key, name, rule, offset, limit, inner, bridge, variant):
    text, ranks, rows, wrong = variant
    first = min(len(rows), offset)
    end = None if limit is None else offset + limit
    window, tuples = rows[offset:end], ranks[offset:end]
    if key in ("edge-tie", "probe-tiewide"):
        assert tuples[0] == tuples[-1] == ranks[end]
    if key == "probe-ninth":
        # Height is functional on every represented witness. Its second
        # occurrence binds a fresh variable without multiplying solutions.
        prop = "urn:wt:st:height"
        assert graph.forward[prop] and all(len(v) == 1 for v in graph.forward[prop].values())
        atom = f"?w <{prop}> ?h . "
        assert text.count(atom) == 1
        text = text.replace(atom, atom + f"?w <{prop}> ?other . ")
    hist = inside = None
    if limit is None or not 1 <= limit <= 4096:
        route, markers = "inactive", []
    elif key == "probe-ninth":
        route, markers = "fallback", ["PAGE336 fallback"]
    else:
        hist = inside = 0
        if tuples:
            lo, hi = tuples[0], tuples[-1]
            hist = sum(len({lo[:depth], hi[:depth]}) for depth in range(4))
            inside = sum(lo < t < hi for t in tuples)
        route, label = ("recover", "PAGE339 recover") if inner > 128 else ("rank", "PAGE336 rank")
        markers = [bridge, (f"{label} rows={len(rows)} inner={inner} first={first} "
                            f"output={len(window)} histograms={hist} interior={inside}")]
    size, body = truth.commitment(window, COLUMNS)
    clause = "" if limit is None else f" LIMIT {limit}"
    result = dict(base=name, section=key.split("-")[0], rule=rule,
                  query=f"{text}{clause} OFFSET {offset}", start=offset, limit=limit,
                  output_first=first, inner=inner, rows=len(window), full=len(rows),
                  body_bytes=size, body_sha256=body, markers=markers, route=route,
                  histograms=hist, interior=inside, hidden_sensitive=window != wrong[offset:end])
    return result, window


def query_hash(ref):
    return digest((ref["query"] + "\n").encode("ascii"))


def arq_checks(index, refs, generated, status):
    """Verify the independent 68-query rehearsal, including zero-row responses."""
    arq = index["arq"]
    folder = ROOT / "arq"
    graph = arq["graph"]
    requests = "".join(f"{k}\t{ref['query']}\n" for k, ref in sorted(refs.items())).encode("ascii")
    assert arq["protocol"] == "Jena ARQ 5.4.0" and arq["matched"] == len(refs) == 68
    assert arq["data"] == index["data_pin"] and arq["requests"] == digest(requests)
    assert arq["rows"] == sum(r["rows"] for r in refs.values()) == 14925
    assert arq["graph"] == json.loads((ROOT / "provenance.json").read_bytes())["arq"]["graph_sha256"]
    assert arq["status"] == digest(status)
    lines = ["name\tstatus\tbytes\tsha256\n"]
    for name, (size, h) in sorted(generated.items()):
        lines.append(f"{name}\tok\t{size}\t{h}\n")
    assert "".join(lines).encode() == status
    assert (folder / "complete").read_bytes() == (
        f"ARQ 5.4.0\t{graph}\t{arq['requests']}\t68\t{digest(status)}\n").encode()
    inputs = {f"queries/{k}.rq": query_hash(v) for k, v in refs.items()}
    inputs.update({"graph.nt": graph, "requests.tsv": digest(requests)})
    # The companion source kit covers the launcher. Verify the remaining
    # original ARQ manifest from retained bytes and regenerated inputs.
    log = dict(line.split("  ")[::-1] for line in (folder / "historical.sha256").read_text("ascii").splitlines())
    assert log.pop("RankReplay.java") == "32cedb5a618dab0769998115fa85f86a83c39edcec56fb43fd5138f125c3b8c1"
    assert (folder / "java.rc").read_bytes() == b"0\n"
    expected = {k: digest((folder / k).read_bytes()) for k in ("java.rc", "java.out", "java.err")}
    expected.update({"checked.json": digest(pack(arq)), "source.json": digest(pack(inputs)),
                     "inputs/requests.tsv": digest(requests), "arq/complete": digest((folder / "complete").read_bytes()),
                     "arq/status.tsv": digest(status)})
    assert log == expected


def reconstruct(source, index):
    source = source.resolve()
    prov, graph, truth, diagnostics, jena_body = parent(source, index)
    inputs = prov["inputs"]
    expected = read_table(source / "data/expected.tsv")
    stats = read_table(source / "data/diagnostics.tsv")
    arq = read_table(source / "jena/status.tsv")
    text = (source / "data/requests.tsv").read_text("ascii")
    queries = dict(line.split("\t") for line in text.splitlines())
    assert list(queries) == BASES
    total, variants, mismatch, outer = 0, {}, {}, {}
    for name, query in queries.items():
        assert digest((query + "\n").encode()) == inputs["data"][f"queries/{name}.rq"]
        keys, columns, sizes = products(graph, truth, diagnostics, query, stats[name])
        outer[name] = sizes
        n, full = len(keys), expected[name]
        assert n == int(full["rows"]) == int(stats[name]["rows"])
        total += n
        rows = [(g, a, b) for g, a, _, b in keys]
        raw = jena_body(COLUMNS, rows)
        assert arq[name]["status"] == "ok" and len(raw) == int(arq[name]["bytes"])
        assert digest(raw) == arq[name]["sha256"] == inputs["jena"][f"answers/{name}.json"]
        assert truth.commitment(rows, COLUMNS) == (int(full["body_bytes"]), full["body_sha256"])
        assert full["body_sha256"] == prov["arq"]["verified"][name]
        for rule in ("gahb", "aghb", FRESH[name][0]):
            data = directed(query, keys, columns, rule)
            variants[name, rule] = data
            text, _, visible, wrong = data
            mismatch[name, rule] = next((i for i, v in enumerate(visible) if v != wrong[i]), -1)
            if rule == "gahb":
                assert text == query and visible == rows and wrong == sorted(rows)
                assert mismatch[name, rule] == int(stats[name]["first_wrong"])
            if rule == "aghb":
                assert visible == sorted(rows, key=lambda t: t[1])
                assert (mismatch[name, rule] >= 0) == name.endswith("late")
    assert total == 179577
    refs, responses = {}, {}
    for name in BASES:
        bridge = json.loads(expected[name]["markers_T"])[0]
        assert bridge.startswith("BRIDGE190 Bits Few ")
        n = int(stats[name]["rows"])
        for key, rule, offset, limit in windows(name, n, mismatch):
            assert key not in refs and offset >= 0
            inner = outer[name][1 if rule == "gahb" else 0]
            refs[key], result = page(graph, truth, key, name, rule, offset, limit, inner, bridge, variants[name, rule])
            body = jena_body(COLUMNS, result)
            responses[key] = len(body), digest(body)
        u, v = refs["cross-" + name], refs["stress-" + name]
        assert all(u[k] == v[k] for k in ("full", "start", "rows", "body_bytes", "body_sha256", "hidden_sensitive"))
        assert u["inner"] > 128 and u["inner"] != v["inner"]
    assert len(refs) == len({x["query"] for x in refs.values()}) == 68
    assert [sum(x["hidden_sensitive"] for x in refs.values() if x["section"] == s)
            for s in ("random", "stress", "fresh", "cross")] == [0, 5, 7, 5]
    generated = {f"queries/{k}.rq": query_hash(v) for k, v in refs.items()}
    generated["provenance.json"] = digest(pack(prov))
    generated["cases.json"] = digest(pack(refs))
    assert generated["cases.json"] == "dfcc23315e55f33ffa60aec6dd8369757f5e4fed64844a020ff86971b5047acd"
    assert digest(canonical(generated).encode()) == index["data_pin"]
    arq_checks(index, refs, responses, (ROOT / "arq/status.tsv").read_bytes())
    return json.loads(pack(refs)), responses


def references(refs, responses):
    records = [dict(key=k, query_sha256=query_hash(ref),
                 arq_bytes=responses[k][0], arq_sha256=responses[k][1],
                 **{name: value for name, value in ref.items() if name not in {"query", "markers"}})
            for k, ref in refs.items()]
    # Independent commitment computed from the earlier rank panel's
    # references.tsv, ignoring the selector-dependent predictions.
    fields = ("query_sha256", "body_sha256", "rows", "body_bytes", "start", "limit", "full", "hidden_sensitive")
    prior = {r["key"]: [str(r[k]) if r[k] is not None else "" for k in fields]
             for r in records if r["section"] in ("random", "stress", "edge")}
    assert len(prior) == 36
    assert digest(pack(prior)) == "1ce40bf13b62fd5c35bbdb70cb732656bbe5d033e0e5c70d8bca5aa6fc868ab0"
    return records
