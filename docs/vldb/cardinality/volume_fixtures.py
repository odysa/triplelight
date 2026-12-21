"""Inspect every memoized, uncached and independent ARQ outcome on the tiny graphs."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from . import java, volume_arq, volume_cases, volume_io, volume_peer
from .capture import canonical
from audit_pack import parse, require
from prepare import digest


def token(obj):
    kind = obj["type"]
    value = obj["value"]
    require(isinstance(value, str), "unexpected binding")
    if kind in {"uri", "bnode"}:
        require(obj.keys() == {"type", "value"}, "ill-typed identifier")
        return f"<{value}>" if kind == "uri" else "_:" + value
    require(kind in {"literal", "typed-literal"} and set(obj) <= {"type", "value", "datatype", "xml:lang"}
            and not ("xml:lang" in obj and "datatype" in obj), "invalid literal")
    text = json.dumps(value, ensure_ascii=False)
    if "xml:lang" in obj:
        return text + "@" + obj["xml:lang"].lower()
    if obj.get("datatype", "http://www.w3.org/2001/XMLSchema#string") != "http://www.w3.org/2001/XMLSchema#string":
        return text + "^^<" + obj["datatype"] + ">"
    return text


def decode(body):
    data = parse(body)
    names = ["?" + tag for tag in data["head"]["vars"]]
    rows = [{"?" + tag: token(term) for tag, term in row.items()} for row in data["results"]["bindings"]]
    return volume_peer.key(sorted(names), rows)


def graph_test(db):
    return ("SELECT * WHERE { ?s ?p ?o }", [dict(zip(("?s", "?p", "?o"), row)) for row in db])


def arq(folder, runtime, hdt, db, cases):
    queries = [graph_test(db)[0], *(q for q, _ in cases)]
    replies = volume_arq.ask(folder, "arq", runtime, hdt, len(db), queries, timeout=300)
    return compare(replies, db, cases)


def compare(replies, db, cases):
    graph_probe = graph_test(db)
    outcomes = Counter()
    differences = []
    check = sha256()
    for i, ((query, answers), (status, body, reported)) in enumerate(zip([graph_probe, *cases], replies, strict=True), -1):
        names = sorted(set(re.findall(r"\?[a-zA-Z][a-zA-Z0-9_]*", query)))
        expected = volume_peer.key(names, answers)
        observed = None
        if status == "ok":
            try:
                observed = decode(body)
                require(reported is None or observed["rows"] == reported, "worker header")
                status = "match" if observed == expected else "different"
            except (ValueError, TypeError, KeyError) as exc:
                status = "invalid_" + type(exc).__name__
        item = dict(i=i, query_sha256=digest(query.encode()), status=status, expected=expected, peer=observed)
        if i == -1:
            graph_entry = item
            continue
        check.update(canonical(item))
        outcomes[status] += 1
        if status != "match":
            differences.append(item)
    return dict(graph=graph_entry, statuses=outcomes, differences=differences, records_sha256=check.hexdigest())


def run(directory, runtime, suite):
    folder = directory / suite
    folder.mkdir()
    db, cases = volume_cases.bags(suite)
    nt, hdt = folder / "graph.nt", folder / "graph.hdt"
    source = "".join(" ".join(t) + " .\n" for t in db).encode()
    nt.write_bytes(source)
    java.execute(folder, "dataset", [*runtime, "TinyHdt", nt, hdt])
    tests = [(q, "count", len(rows)) for q, rows in cases]
    if suite == "typed":
        tests.extend((q, status, None) for q, status in volume_cases.negatives())
    keys = list(range(len(tests)))
    payload = "".join(q + "\n" for q, _, _ in tests).encode()
    raw = java.execute(folder, "syntax", [*runtime, "HdtVolume"], payload)
    syntax = volume_io.shapes(raw, keys)
    out = {}
    for mode in ("fixture", "uncached"):
        raw = java.execute(folder, mode, [*runtime, "HdtVolume", hdt, str(len(db)), mode], payload, 330)
        meta, data = volume_io.decode(raw, keys, syntax, fixture=True)
        require(meta["triples"] == len(db), "wrong TinyHdt")
        failures = []
        counters = Counter()
        peak = 0
        for row, (query, status, count) in zip(data, tests, strict=True):
            if row["status"] != status or row["rows"] != count:
                failures.append(dict(actual=row, expected=status, count=count, query_sha256=digest(query.encode())))
            peak = max(peak, row["metrics"]["peak_live"])
            counters.update(row["metrics"])
        del counters["peak_live"]
        out[mode] = dict(graph=meta, totals=counters, peak_live=peak, results=Counter(r["status"] for r in data),
                         records_sha256=digest(raw), differences=failures)
    peer = arq(folder, runtime, hdt, db, cases)
    return dict(source_sha256=digest(source), queries_sha256=digest(payload),
                syntax=Counter(s[0] for s in syntax.values()),
                explicit_sha256=digest(canonical(tests)), cases=len(cases), negative=len(tests) - len(cases),
                arq=peer, workers=out)


def verify(tool, output):
    output.mkdir()
    runtime = volume_io.compile_volume(tool, output)
    return dict(format="wd-path-volume-graph-checks-v1", dependency=java.PIN, version="4.3.2",
                sources=volume_io.commitments(), suites={k: run(output, runtime, k) for k in volume_cases.SUITES})


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("tool", type=Path)
    args.add_argument("scratch", type=Path)
    options = args.parse_args()
    print(json.dumps(verify(options.tool, options.scratch), sort_keys=True, indent=2))
