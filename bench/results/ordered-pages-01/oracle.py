"""Expand witness bags independently of the page implementation and the acquisition scorer."""
from collections import defaultdict
import csv
import hashlib
import itertools
import json
from pathlib import Path
import runpy


if not __debug__:
    raise RuntimeError("Assertions required. Remove -O and -OO.")

ROOT = Path(__file__).resolve().parent
MEASUREMENTS = ROOT / "measurements"
GUARDED = ROOT.parent / "ordered-groups-05/guarded/source"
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


def verify_manifest(directory, pin):
    raw = (directory / "SHA256SUMS").read_bytes()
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
    import fixtures
    import truth
    assert Path(truth.__file__).parent == Path(fixtures.__file__).parent == source
    rdf = fixtures.graph_bytes()
    assert digest(rdf) == data["graph.nt"] == arq["graph_sha256"]
    graph = truth.Graph(rdf)
    assert graph.count == 73976
    return prov, graph, truth, helpers["jena_body"]


def witness_keys(graph, truth, query):
    """Factor at the unique root. Preserve witnesses as lists, never set projections."""
    q = truth.parse(query)
    assert q.columns == COLUMNS
    assert q.keys in (tuple((k, False) for k in ("?g", "?a", h, "?b")) for h in ("?h", "?x"))
    root, *rest = q.atoms
    assert root[0] == "?k" and len(rest) == 7
    (binding,) = graph.bgp([root], {})
    # Partition the two arms by variable connectivity after binding ?k.
    pending = [(atom, {t for t in atom if t.startswith("?")} - {"?k"}) for atom in rest]
    left, right = [], []
    xs, ys = {"?x"}, {"?y"}
    while pending:
        for atom, names in pending:
            if names & xs or names & ys:
                group, frontier = (left, xs) if names & xs else (right, ys)
                group.append(atom)
                frontier.update(names)
                pending.remove((atom, names))
                break
        else:
            raise AssertionError("disconnected arm")
    assert xs.isdisjoint(ys)
    xrows = defaultdict(list)
    yrows = defaultdict(list)
    for r in graph.bgp(left, binding):
        xrows[r["?x"]].append((r["?g"], r[q.keys[2][0]]))
    for r in graph.bgp(right, binding):
        yrows[r["?y"]].append((r["?a"], r["?b"]))
    backward = (q.start == "?y") != q.reverse
    rel = (graph.inverse if backward else graph.forward)[q.prop]
    keys = []
    for x, lx in xrows.items():
        for y in truth.positive(rel, x) & yrows.keys():
            keys.extend((g, a, h, b) for (g, h), (a, b) in itertools.product(lx, yrows[y]))
    keys.sort()
    return keys, sum(map(len, yrows.values()))


def draw(name, n):
    count = n - 31
    for nonce in itertools.count():
        h = int(digest(f"rankpages338/v1/{name}/{nonce}".encode()), 16)
        if h < 2**256 - 2**256 % count:
            return h % count


def requests(name, n, wrong):
    late = name.removesuffix("ok") + "late" if name.endswith("ok") else name
    pivot = wrong.get(late, -1)
    stress = n - 32 if pivot < 0 else min(n - 32, pivot - 15)
    start = draw(name, n)
    assert 0 <= stress <= n - 32 and stress != start
    yield "random-" + name, start, 32
    yield "stress-" + name, stress, 32
    for label, parent_name, offset, limit in EDGES:
        if name == parent_name:
            yield "edge-" + label, offset, limit


def predicted(slice_keys, n, first, limit, inner, bridge):
    if limit is None or limit < 1 or limit > 4096:
        return "inactive", [], None, None
    if inner > 128:
        return "fallback", [bridge, "PAGE336 fallback"], None, None
    histograms = interior = 0
    if slice_keys:
        lo, hi = slice_keys[0], slice_keys[-1]
        # At each of four tree depths, count distinct boundary-node prefixes.
        histograms = sum(len({lo[:k], hi[:k]}) for k in range(4))
        interior = sum(lo < key < hi for key in slice_keys)
    marker = (f"PAGE336 rank rows={n} inner={inner} first={first} output={len(slice_keys)} "
              f"histograms={histograms} interior={interior}")
    return "rank", [bridge, marker], histograms, interior


def reconstruct(source, index):
    source = source.resolve()
    prov, graph, truth, jena_body = parent(source, index)
    inputs = prov["inputs"]
    expected = read_table(source / "data/expected.tsv")
    stats = read_table(source / "data/diagnostics.tsv")
    arq = read_table(source / "jena/status.tsv")
    text = (source / "data/requests.tsv").read_text("ascii")
    queries = dict(line.split("\t") for line in text.splitlines())
    assert list(queries) == BASES
    wrong = {k: int(v["first_wrong"]) for k, v in stats.items()}
    refs, total = {}, 0
    for name, query in queries.items():
        assert digest((query + "\n").encode()) == inputs["data"][f"queries/{name}.rq"]
        keys, inner = witness_keys(graph, truth, query)
        n, full = len(keys), expected[name]
        assert n == int(full["rows"]) == int(stats[name]["rows"])
        assert inner == int(stats[name]["inner"])
        total += n
        rows = [(g, a, b) for g, a, _, b in keys]
        raw = jena_body(COLUMNS, rows)
        assert arq[name]["status"] == "ok" and len(raw) == int(arq[name]["bytes"])
        assert digest(raw) == arq[name]["sha256"] == inputs["jena"][f"answers/{name}.json"]
        assert truth.commitment(rows, COLUMNS) == (int(full["body_bytes"]), full["body_sha256"])
        assert full["body_sha256"] == prov["arq"]["verified"][name]
        visible = sorted(rows)
        assert next((i for i, x in enumerate(rows) if visible[i] != x), -1) == wrong[name]
        bridge = json.loads(full["markers_T"])[0]
        assert bridge.startswith("BRIDGE190 Bits Few ")
        for key, offset, limit in requests(name, n, wrong):
            first = min(n, offset)
            stop = None if limit is None else offset + limit
            page = rows[offset:stop]
            if key == "edge-tie":
                assert keys[offset] == keys[stop - 1] == keys[stop]
            route, markers, hist, interior = predicted(keys[offset:stop], n, first, limit, inner, bridge)
            size, body = truth.commitment(page, COLUMNS)
            clause = "" if limit is None else f" LIMIT {limit}"
            assert key not in refs
            refs[key] = dict(base=name, section=key.split("-")[0],
                             query=f"{query}{clause} OFFSET {offset}", start=offset, limit=limit,
                             output_first=first, rows=len(page), inner=inner, full=n,
                             body_bytes=size, body_sha256=body, markers=markers, route=route,
                             histograms=hist, interior=interior, hidden_sensitive=page != visible[offset:stop])
    assert total == 179577 and len(refs) == len({x["query"] for x in refs.values()}) == 36
    assert [sum(x["hidden_sensitive"] for x in refs.values() if x["section"] == s)
            for s in ("random", "stress")] == [0, 5]
    generated = {f"queries/{k}.rq": query_hash(v) for k, v in refs.items()}
    generated["provenance.json"] = digest(pack(prov))
    generated["cases.json"] = digest(pack(refs))
    assert generated["cases.json"] == "f4f198d133f258297bd2b8f19c530d904ad29500c25f7da148ecf6bac162a98c"
    assert digest(canonical(generated).encode()) == index["data_pin"]
    # Recover the original JSON field order used in the sealed TSV headers.
    return json.loads(pack(refs))


def query_hash(ref):
    return digest((ref["query"] + "\n").encode("ascii"))


def references(refs):
    return [dict(key=k, query_sha256=query_hash(ref),
                 **{name: value for name, value in ref.items() if name not in {"query", "markers"}})
            for k, ref in refs.items()]
