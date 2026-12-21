"""Compare complete, unordered typed bags on the public 10-triple packet."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace

from . import volume_packet, volume_peer
from audit_pack import require
from prepare import digest
from worker import Worker

MODES = {"ids": "wdbench-ids", "owned": "wdbench-owned", "http": "triplelight"}
LIMITS = dict(cache_mb=8, memory_mb=128, timeout=5, grace=3, startup_timeout=30,
              max_rows=100_000, max_bytes=8 << 20)


def requests():
    files = volume_packet.packet()
    manifest = json.loads(files["manifest.json"])
    queries = json.loads(files["queries.json"])
    for probe in manifest["cases"]:
        label = probe["label"]
        yield label, queries[label], probe["typed"]


def compare(answers):
    rows = []
    for (label, query, expected), (status, body, n) in zip(requests(), answers, strict=True):
        row = dict(label=label, query_sha256=digest(query.encode()), expected=expected, status=status)
        if status == "ok":
            try:
                observed = volume_packet.typed(body, False)
                require(n is None or n == observed[0], "wrong row header")
                row.update(observed=observed, status="match" if observed == expected else "different")
                if observed != expected:
                    row["body"] = json.loads(body)
            except (ValueError, TypeError, KeyError, AssertionError) as exc:
                row.update(status="invalid_response", error=type(exc).__name__, body_sha256=digest(body))
        else:
            require(body is None, "error with body")
        rows.append(row)
    return dict(results=rows, statuses=Counter(r["status"] for r in rows))


def worker_replies(arm, binary, directory, env, triples, queries):
    info = SimpleNamespace(**LIMITS, store=directory / "db", expected_triples=triples)
    worker = Worker(arm, binary, info, str(directory / "tmp"))
    aborted = False
    with (directory / f"{arm}.log").open("xb") as errors:
        try:
            worker.start(environment=env, stderr=errors)
            for query in queries:
                if aborted:
                    yield "unattempted", None, None
                    continue
                record, body = worker.ask(query.encode())
                aborted = record.get("aborted", False)
                n = record.get("id_rows" if arm == "ids" else "owned_rows")
                yield record["status"], body, n
        finally:
            worker.stop()


def verified(folder):
    revision = (folder / "revision").read_text().strip()
    checks = {k: v for v, k in (s.split() for s in (folder / "checksums").read_text().splitlines())}
    binaries = {k: digest((folder / k).read_bytes()) for k in ["revision", *MODES.values()]}
    require(all(checks[k] == v for k, v in binaries.items()), "changed binaries")
    return revision, binaries


def build(folder, directory, data):
    directory.mkdir()
    (directory / "tmp").mkdir()
    graph = directory / "graph.nt"
    graph.write_bytes(data)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TRIPLELIGHT_", "TL_"))}
    env["RAYON_NUM_THREADS"] = "1"
    cmd = [folder / "triplelight", "build-disk", graph, directory / "db",
           "--build-external", "--parallel-load=1", "--build-memory-mb=256"]
    with (directory / "build.log").open("xb") as log:
        subprocess.run(cmd, env=env, timeout=90, check=True, stdout=log, stderr=log)
    return env


def native(folder, directory):
    revision, binaries = verified(folder)
    env = build(folder, directory, volume_packet.packet()["graph.nt"])
    queries = [q for _, q, _ in requests()]
    arms = {k: compare(worker_replies(k, folder / name, directory, env, len(volume_packet.GRAPH), queries))
            for k, name in MODES.items()}
    return dict(revision=revision, binaries=binaries, limits=LIMITS, arms=arms)


def oxigraph(ox):
    require(ox.__version__ == volume_peer.VERSION, "different PyOxigraph")
    store = ox.Store()
    store.load(input=volume_packet.packet()["graph.nt"], format=ox.RdfFormat.N_TRIPLES)
    require(len(store) == len(volume_packet.GRAPH), "wrong graph size")

    def answers():
        for _, query, _ in requests():
            try:
                body = store.query(query).serialize(format=ox.QueryResultsFormat.JSON)
            except Exception as exc:
                yield type(exc).__name__, None, None
            else:
                yield "ok", body, None

    return dict(version=ox.__version__, arms=dict(oxigraph=compare(answers())))


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("native", type=Path, nargs="?")
    args.add_argument("scratch", type=Path, nargs="?")
    options = args.parse_args()
    if options.native is None and options.scratch is None:
        import pyoxigraph
        receipt = oxigraph(pyoxigraph)
    elif options.native and options.scratch:
        receipt = native(options.native, options.scratch)
    else:
        args.error("supply both binary folder and scratch or neither")
    receipt["manifest"] = digest(volume_packet.packet()["manifest.json"])
    print(json.dumps(receipt, sort_keys=True, indent=2))
