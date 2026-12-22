"""Counterfactual path substitution and contextual joins inside correlated EXISTS."""
import argparse
import json
from pathlib import Path

from . import java, volume_anchor as packet, volume_arq, volume_fixtures, volume_peer, volume_probe
from .volume_anchor_check import check, peer
from audit_pack import require
from prepare import digest


def settings(t, p, m, b, v):
    # One term m, two terms b and two columns v hold the truth value of one test.
    values = f"VALUES ?x {{ {t} }}"
    tag = f"VALUES ?tag {{ {t} }}"
    left, right = f"?x {p} ?y", f"?y {p} ?x"
    for name, body, substitute, context in (
        ("left", left, m, v),
        ("right", right, m, v),
        ("repeat", f"?x {p} ?x", b, v),
        ("mixed", f"?x {p} {t}", b, m),
        ("mixed-right", f"{t} {p} ?x", b, m),
        ("nested", f"FILTER EXISTS {{ {left} }}", m, v),
    ):
        yield name, "?x", f"{values} FILTER EXISTS {{ {body} }}", substitute, context
    yield "negative", "?x", f"{values} FILTER NOT EXISTS {{ {left} }}", not m, not v
    yield "bind", "?x", f"BIND({t} AS ?x) FILTER EXISTS {{ {left} }}", m, v
    yield "inner", "?tag", f"{tag} FILTER EXISTS {{ {values} FILTER EXISTS {{ {left} }} }}", m, v
    yield "local", "?tag", f"{tag} FILTER EXISTS {{ {values} {left} }}", v, v
    subquery = f"{{ SELECT ?tag WHERE {{ {tag} {values} {left} }} }}"
    yield "shadow", "?x", f"{values} FILTER EXISTS {{ {subquery} }}", v, v
    free = "VALUES ?x { UNDEF }"
    yield "unbound", "?tag", f"{tag} {free} FILTER EXISTS {{ ?x {p} {t} }}", m, m


def requests(graph):
    require(graph in packet.GRAPHS, "wrong graph")
    for tag, t in (("missing", packet.M), ("predicate", packet.P)):
        for name, form, m, b, a in packet.FORMS:
            path = "".join({"p": packet.P, "q": packet.Q}.get(symbol, symbol) for symbol in form)
            counts = (a, a, a) if graph == "active" else (m, b, 0)
            for label, select, body, s, c in settings(t, path, *counts):
                q = f"SELECT {select} WHERE {{ {body} }}"
                yield tuple(packet.Request(f"{tag}/{name}/{label}", q, (select,), t, int(value > 0))
                            for value in (s, c))


def readings(graph):
    """Cross the correlation choice with the initial step reading, for post hoc sensitivity."""
    cases = iter(requests(graph))
    scores = {q.label: q.expected for q in packet.requests(graph, grounded_step=True)}
    for tag, t in (("missing", packet.M), ("predicate", packet.P)):
        for name, form, *_ in packet.FORMS:
            path = "".join({"p": packet.P, "q": packet.Q}.get(symbol, symbol) for symbol in form)
            prefix = f"{tag}/{name}"
            counts = (scores[f"{prefix}/{suffix}"] for suffix in ("left", "ground", "columns"))
            for label, select, body, s, c in settings(t, path, *counts):
                x, y = next(cases)
                require(x.query == y.query == f"SELECT {select} WHERE {{ {body} }}"
                        and x.label == y.label == f"{prefix}/{label}", "changed case order")
                yield x.expected, y.expected, int(s > 0), int(c > 0)
    require(next(cases, None) is None, "incomplete sensitivity study")


def compare(directory, *, native=None, tool=None, ox=None):
    directory.mkdir()
    out = dict(format="wd-anchor-correlation-v1", attempts={})
    if native:
        revision, binaries = volume_probe.verified(native)
        out.update(revision=revision, binaries=binaries, limits=volume_probe.LIMITS)
    if tool:
        runtime = volume_arq.compile_memory(tool, directory)
        out.update(jars=java.PIN, java_sources=java.source_hashes(), memory_sha256=digest(volume_arq.MEMORY.read_bytes()))
    if ox:
        require(ox.__version__ == volume_peer.VERSION, "unknown peer")
        out.update(pyoxigraph=volume_peer.VERSION)
    for label, db in packet.GRAPHS.items():
        sub, ctx = zip(*requests(label), strict=True)
        require(len(set(x.label for x in sub)) == len(sub), "duplicate case")
        probes = [volume_fixtures.graph_test(db)[0], *(x.query for x in sub)]
        nt = packet.serialized(db)
        folder = directory / label
        folder.mkdir()
        arms = {}
        if native:
            work = folder / "native"
            env = volume_probe.build(native, work, nt)
            for name, binary in volume_probe.MODES.items():
                replies = volume_probe.worker_replies(name, native / binary, work, env, len(db), probes)
                arms[name] = check(sub, db, replies)
        if ox:
            arms["pyoxigraph"] = check(sub, db, peer(ox, probes, nt))
        if tool:
            path, hdt = folder / "graph.nt", folder / "graph.hdt"
            path.write_bytes(nt)
            java.execute(folder, "build", [*runtime, "TinyHdt", path, hdt])
            for name, file in (("memory", path), ("hdt", hdt)):
                answers = volume_arq.ask(folder, name, runtime, file, len(db), probes, model=name == "memory")
                arms[name] = check(sub, db, answers)
        require(arms, "supply a worker")
        out["attempts"][label] = dict(substitution=packet.pin(sub), context=packet.pin(ctx),
                                      graph=digest(nt), arms=arms)
    return out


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
    report = compare(options.scratch, native=options.native, tool=options.tool, ox=module)
    print(json.dumps(report, sort_keys=True, indent=2))
