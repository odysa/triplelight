"""Optional direct ARQ rehearsal of every exact page. This module never launches Java."""

import os
from pathlib import Path
import json
import lzma
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import panel as p
JENA = p.KIT.parent / "jena"

GRAPH = "7c22e69811998338f7673df0135922398ef8c60b5cbe22d26845c4753d6f8777"
REQUESTS = "351df47df02c366111088aec7807db13b61566453418d6d29ad1e3031afa9c8b"
UPSTREAM = "ee560aa94fefa2a0bb5555c36afa67f2d44ee72694be71eb95c5f3a6892aa68e"
JARS = "d8392663acb1ba97214f106ba62b3ac3cc3b4b26fc9e3d8d6e4cea27c307794b"


SOURCE = "56b12fe2f414f977185d9093ae7e3a6ba81754e6ca778aa4e128c49fc0b2a2fe"
LAUNCHER = "32cedb5a618dab0769998115fa85f86a83c39edcec56fb43fd5138f125c3b8c1"


def launcher():
    java = JENA / "RankReplay.java"
    assert p.sha(java) == LAUNCHER
    return java.read_text()


def cases():
    file = p.KIT.parent / "history/cases.json"
    assert p.sha(file) == "dfcc23315e55f33ffa60aec6dd8369757f5e4fed64844a020ff86971b5047acd"
    refs = p.load(file)
    assert len(refs) == p.TOTAL
    return refs


def files():
    with lzma.open(JENA / "graph.nt.xz") as src:
        graph = src.read(4_000_000)
        assert not src.peek(1) and p.digest(graph) == GRAPH
    refs = cases()
    contents = {"graph.nt": graph}
    queries = []
    for name, ref in sorted(refs.items()):
        assert re.fullmatch("[a-z0-9-]+", name)
        query = ref["query"]
        contents[f"queries/{name}.rq"] = (query + "\n").encode()
        queries.append(name + "\t" + query + "\n")
    contents["requests.tsv"] = "".join(queries).encode()
    assert p.digest(contents["requests.tsv"]) == REQUESTS
    hashes = {key: p.digest(body) for key, body in contents.items()}
    assert p.digest((p.canonical(hashes) + "\n").encode()) == SOURCE
    return contents


def prepare(d):
    contents = files()
    d.mkdir()
    inputs = d / "inputs"
    (inputs / "queries").mkdir(parents=True)
    for name, data in contents.items():
        with (inputs / name).open("xb") as output:
            output.write(data)
    (d / "RankReplay.java").write_text(launcher())
    p.save(d / "source.json", p.inventory(inputs))
    assert p.sha(d / "source.json") == SOURCE
    print(REQUESTS)


def paths():
    manifest = JENA / "arq-classpath.sha256"
    assert p.sha(manifest) == JARS
    entries = [s.split("  ") for s in manifest.read_text().splitlines()]
    libs = [Path(os.environ["PG339_LIB"]).resolve() / name for _, name in entries]
    java = Path(os.environ["JAVA_HOME"]).resolve() / "bin/java"
    assert java.is_file() and "\n" not in str(java)
    for lib, (h, name) in zip(libs, entries, strict=True):
        assert lib.name == name and os.pathsep not in str(lib) and "\n" not in str(lib)
        assert p.sha(lib) == h
    assert len(libs) == len(set(libs)) == 39
    print(java)
    print(os.pathsep.join(map(str, libs)))


def unique(pairs):
    d = dict(pairs)
    assert len(d) == len(pairs)
    return d


def assess(payload, ref):
    columns = ("g", "a", "b")
    obj = json.loads(payload, object_pairs_hook=unique)
    assert set(obj) == {"head", "results"} and obj["head"] == {"vars": list(columns)}
    assert set(obj["results"]) == {"bindings"}
    rows = obj["results"]["bindings"]
    assert type(rows) is list and len(rows) == ref["rows"]
    bindings = []
    for row in rows:
        assert type(row) is dict and set(row) == set(columns)
        normalized = {}
        for name in columns:
            term = row[name]
            assert set(term) == {"type", "value"} and term["type"] == "uri"
            value = term["value"]
            assert type(value) is str and value.isascii() and value.startswith("urn:")
            normalized[name] = {"type": "uri", "value": value}
        bindings.append(normalized)
    doc = {"head": {"vars": columns}, "results": {"bindings": bindings}}
    data = json.dumps(doc, separators=(",", ":"), allow_nan=False).encode()
    assert (len(data), p.digest(data)) == (ref["body_bytes"], ref["body_sha256"])
    return len(rows)


def verify(d):
    refs = cases()
    inputs = d / "inputs"
    assert p.sha(d / "source.json") == SOURCE
    p.equal(p.inventory(inputs), p.load(d / "source.json"))
    assert p.sha(inputs / "requests.tsv") == REQUESTS and p.sha(inputs / "graph.nt") == GRAPH
    assert (d / "RankReplay.java").read_text() == launcher()
    assert p.load(d / "java.rc") == 0
    folder = d / "arq"
    status = folder / "status.tsv"
    replies = folder / "answers"
    assert set(p.inventory(replies)) == {f"{k}.json" for k in refs}
    assert (
        folder / "complete"
    ).read_text() == f"ARQ 5.4.0\t{GRAPH}\t{REQUESTS}\t{p.TOTAL}\t{p.sha(status)}\n"
    lines = status.read_text().splitlines()
    assert lines[0] == "name\tstatus\tbytes\tsha256"
    rows = 0
    for line, (key, ref) in zip(lines[1:], sorted(refs.items()), strict=True):
        body = (replies / f"{key}.json").read_bytes()
        assert line == f"{key}\tok\t{len(body)}\t{p.digest(body)}"
        assert (inputs / "queries" / f"{key}.rq").read_text() == ref["query"] + "\n"
        rows += assess(body, ref)
    assert rows == sum(r["rows"] for r in refs.values())
    print(
        p.canonical(
            dict(
                protocol="Jena ARQ 5.4.0",
                rows=rows,
                matched=len(refs),
                graph=GRAPH,
                requests=REQUESTS,
                status=p.sha(status),
                data=p.DATA_PIN,
            )
        )
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["paths"]:
        paths()
    else:
        op, directory = sys.argv[1:]
        {"prepare": prepare, "verify": verify}[op](Path(directory))
