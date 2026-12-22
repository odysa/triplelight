"""Cross-check independent explicit bags, original path counting and external SELECT engines."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import java, volume_acquire, volume_fixtures, volume_images, volume_io, volume_peer, volume_probe
from .capture import canonical
from audit_pack import require, same
from prepare import digest


def numeric(folder, runtime, graph, panel, preregistered):
    keys = panel.keys
    raw = java.execute(folder, "syntax", [*runtime, "HdtVolume"], panel.payload(range(len(keys))))
    syntax = volume_io.shapes(raw, keys)
    changes = [k for k in keys if not same(preregistered[k], syntax[k])]
    out = {}
    for arm, mode, reverse in (("forward", "fixture", False), ("reverse", "fixture", True),
                               ("uncached", "uncached", False)):
        indices = list(range(len(keys)))
        if reverse:
            indices.reverse()
        ordered = [keys[i] for i in indices]
        raw = java.execute(folder, arm, [*runtime, "HdtVolume", graph, str(len(panel.graph)), mode],
                           panel.payload(indices), 120)
        receipt, rows = volume_io.decode(raw, ordered, syntax, fixture=True)
        require(receipt["triples"] == len(panel.graph), "unexpected graph")
        issues = []
        hits = successes = empty = 0
        for i, r in zip(indices, rows, strict=True):
            status = syntax[r["key"]][0]
            hits += r["metrics"]["hits"]
            if status == "ready":
                expected = len(panel.cases[i][1])
                if r["status"] == "count" and r["rows"] == expected:
                    successes += 1
                    empty += int(expected == 0)
                else:
                    issues.append(dict(i=i, actual=r, expected=expected))
            else:
                require(status == r["status"], "different negative control")
        out[arm] = dict(records_sha256=digest(raw), statuses=Counter(r["status"] for r in rows), hits=hits,
                        matched_counts=successes, matched_empty=empty, differences=issues)
    return dict(syntax_changes=changes, syntax_sha256=digest(canonical(syntax)), arms=out)

def peer(ox, data, probes):
    store = ox.Store()
    store.load(input=data, format=ox.RdfFormat.N_TRIPLES)
    for query in probes:
        try:
            body = store.query(query).serialize(format=ox.QueryResultsFormat.JSON)
        except Exception as exc:
            yield type(exc).__name__, None, None
        else:
            yield "ok", body, None


def images(checkout, scratch, *, tool=None, native=None, ox=None):
    scratch.mkdir()
    record = volume_acquire.registration()
    out = dict(format="wd-path-images-v1", registration=volume_acquire.PIN, attempts={})
    if tool:
        require(volume_io.version() == record["jdk"], "different Java runtime")
        runtime = volume_io.compile_volume(tool, scratch)
        require(same(volume_io.commitments(), record["java_sha256"]), "different path implementation")
        out.update(java=record["jdk"], dependencies=java.PIN)
    if native:
        revision, binaries = volume_probe.verified(native)
        out.update(revision=revision, binaries=binaries, limits=volume_probe.LIMITS)
    if ox:
        require(ox.__version__ == volume_peer.VERSION, "different PyOxigraph version")
        out.update(pyoxigraph=volume_peer.VERSION)
    for label in volume_images.IMAGES:
        panel = volume_images.panel(checkout, label, record)
        folder = scratch / label
        folder.mkdir()
        probes = [volume_fixtures.graph_test(panel.graph)[0]] + [q for q, _ in panel.cases]
        trials = dict(profile=panel.profile(), typed={})
        out["attempts"][label] = trials
        if tool:
            nt, hdt = folder / "graph.nt", folder / "graph.hdt"
            nt.write_bytes(panel.nt())
            java.execute(folder, "dataset", [*runtime, "TinyHdt", nt, hdt])
            trials["counts"] = numeric(folder, runtime, hdt, panel, record["syntax"])
            trials["typed"]["arq"] = volume_fixtures.arq(folder, runtime, hdt, panel.graph, panel.cases)
        if ox:
            trials["typed"]["pyoxigraph"] = volume_fixtures.compare(peer(ox, panel.nt(), probes),
                                                                     panel.graph, panel.cases)
        if native:
            work = folder / "native"
            env = volume_probe.build(native, work, panel.nt())
            for mode, binary in volume_probe.MODES.items():
                replies = volume_probe.worker_replies(mode, native / binary, work, env, len(panel.graph), probes)
                trials["typed"][mode] = volume_fixtures.compare(replies, panel.graph, panel.cases)
        require(trials["typed"], "supply at least one arm")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("scratch", type=Path)
    parser.add_argument("--tool", type=Path)
    parser.add_argument("--native", type=Path)
    parser.add_argument("--pyoxigraph", action="store_true")
    opts = parser.parse_args()
    module = None
    if opts.pyoxigraph:
        import pyoxigraph as module
    results = images(opts.checkout, opts.scratch, tool=opts.tool, native=opts.native, ox=module)
    print(json.dumps(results, sort_keys=True, indent=2))
