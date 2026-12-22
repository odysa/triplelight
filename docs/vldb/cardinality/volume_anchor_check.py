"""Retain typed receipts on both sides of the isolated-anchor correction."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import java, volume_anchor, volume_arq, volume_fixtures, volume_peer, volume_probe
from .capture import canonical
from audit_pack import require
from prepare import digest


def check(cases, graph, replies):
    outcomes = []
    issues = []
    statuses = Counter()
    material = []
    stream = iter(replies)
    status, body, rows = next(stream)
    require(status == "ok" and rows in (len(graph), None), "graph probe failed")
    data = volume_fixtures.decode(body)
    require(data == volume_peer.key(["?o", "?p", "?s"], volume_fixtures.graph_test(graph)[1]),
            "failed graph equality")
    for i, (q, (status, body, announced)) in enumerate(zip(cases, stream, strict=True)):
        observed = None
        expected = q.typed(q.expected)
        if status == "ok":
            try:
                observed = volume_fixtures.decode(body)
                require(announced is None or announced == observed["rows"], "framing")
                require(observed == q.typed(observed["rows"]), "unexpected binding")
                status = "match" if expected == observed else "different"
            except (ValueError, KeyError, TypeError, AssertionError):
                status = "invalid"
        record = [i, q.label, expected, observed, status]
        material.append(record)
        statuses[status] += 1
        if status in ("match", "different"):
            outcomes.append(observed["rows"])
        else:
            outcomes.append(status)
            issues.append(dict(i=i, label=q.label, status=status, expected=expected, observed=observed,
                               reply_sha256=None if body is None else digest(body)))
    return dict(graph=data, statuses=statuses, records_sha256=digest(canonical(material)),
                values=outcomes, issues=issues)


def peer(ox, cases, data):
    store = ox.Store()
    store.load(input=data, format=ox.RdfFormat.N_TRIPLES)
    for query in cases:
        try:
            body = store.query(query).serialize(format=ox.QueryResultsFormat.JSON)
        except Exception as exc:
            yield type(exc).__name__, None, None
        else:
            yield "ok", body, None


def results(scratch, *, native=None, tool=None, ox=None):
    scratch.mkdir()
    result = dict(format="wd-anchor-v1", attempts={})
    if native is not None:
        revision, binaries = volume_probe.verified(native)
        result.update(revision=revision, binaries=binaries, limits=volume_probe.LIMITS)
    if ox:
        require(ox.__version__ == volume_peer.VERSION, "different PyOxigraph installation")
        result["pyoxigraph"] = ox.__version__
    if tool:
        runtime = volume_arq.compile_memory(tool, scratch)
        result.update(jars=java.PIN, java_sources=java.source_hashes(),
                      memory_sha256=digest(volume_arq.MEMORY.read_bytes()))
    for name, graph in volume_anchor.GRAPHS.items():
        folder = scratch / name
        folder.mkdir()
        cases = list(volume_anchor.requests(name))
        require(len(set(c.label for c in cases)) == len(cases), "duplicate label")
        data = volume_anchor.serialized(graph)
        probes = [volume_fixtures.graph_test(graph)[0], *(q.query for q in cases)]
        arms = {}
        if ox:
            arms["pyoxigraph"] = check(cases, graph, peer(ox, probes, data))
        if tool:
            nt, hdt = folder / "graph.nt", folder / "graph.hdt"
            nt.write_bytes(data)
            java.execute(folder, "build", [*runtime, "TinyHdt", nt, hdt])
            for label, path in (("memory", nt), ("hdt", hdt)):
                answers = volume_arq.ask(folder, label, runtime, path, len(graph), probes, model=label == "memory")
                arms[label] = check(cases, graph, answers)
        if native is not None:
            work = folder / "store"
            env = volume_probe.build(native, work, data)
            for mode, binary in volume_probe.MODES.items():
                answers = volume_probe.worker_replies(mode, native / binary, work, env, len(graph), probes)
                arms[mode] = check(cases, graph, answers)
        require(arms, "supply a worker")
        result["attempts"][name] = dict(questions=volume_anchor.pin(cases), graph=digest(data),
                                          expected=[q.expected for q in cases], arms=arms)
    return result


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("scratch", type=Path)
    args.add_argument("--native", type=Path)
    args.add_argument("--tool", type=Path)
    args.add_argument("--pyoxigraph", action="store_true")
    options = args.parse_args()
    module = None
    if options.pyoxigraph:
        import pyoxigraph as module
    report = results(options.scratch, native=options.native, tool=options.tool, ox=module)
    print(json.dumps(report, sort_keys=True, indent=2))
