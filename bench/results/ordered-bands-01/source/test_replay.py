"""Negative tests for both variants, answer integrity and optional five-table replay."""

import argparse
import gzip
import json
import lzma
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay_tables
import verify
import revision
import fixtures
from revision import panel as p


def reject(fn, *args):
    try:
        fn(*args)
    except (AssertionError, ValueError, KeyError, StopIteration):
        return
    raise AssertionError("accepted modified evidence")


def sources():
    root = revision.HERE
    base = json.loads(lzma.decompress((root / "base.json.xz").read_bytes()))
    revision.check_base(base)
    for section, path, value in (
        ("entries", "Cargo.lock", ["100644", "0" * 40]),
        ("sources", revision.MASK, "\n"),
        ("hashes", "bench/vldb/passes.rs", "0" * 64),
    ):
        data = base.copy()
        data[section] = dict(base[section], **{path: value})
        reject(revision.check_base, data)
    files = []
    for name in revision.PINS:
        raw = gzip.decompress((root / name).read_bytes())
        pieces = re.split(rb"(?m)(?=^diff --git )", raw)[1:]
        files.append(revision.overlay(base, pieces)[0])
        reject(revision.overlay, base, pieces[:-1])
        reject(revision.overlay, base, [pieces[0], *pieces])
        bad = pieces[0].replace(b"@@ -", b"@@ -1", 1)
        reject(revision.overlay, base, [bad, *pieces[1:]])
    revision.history(*files)
    bad = files[1].copy()
    bad[revision.MASK] = bad[revision.MASK].replace(
        b"(start + offset).is_multiple_of", b"offset.is_multiple_of"
    )
    reject(revision.history, files[0], bad)


def fixture(root):
    data = root / "data"
    shutil.copytree(p.PANEL / "data", data)
    (data / "graph.nt").write_bytes(fixtures.graph_bytes())
    (data / "queries").mkdir()
    for q in fixtures.requests():
        (data / "queries" / (q.name + ".rq")).write_text(q.text() + "\n")
    p.equal(p.inventory(data), p.manifest(p.PANEL / "inputs.sha256"))
    refs = p.cases(root)
    (data / "queries/stridelate.rq").write_text("ASK {}")
    reject(p.cases, root)
    return refs


def mutations(root, refs, prior):
    tables = {name: list(replay_tables.read(root, name)) for name in replay_tables.normalize.FIELDS}
    replay_tables.replay(tables, refs, prior)
    for name, key in (
        ("calls", "key"),
        ("calls", "ns"),
        ("receipts", "sha256"),
        ("markers", "packed"),
        ("sessions", "samples_sha256"),
        ("sessions", "markers_sha256"),
        ("sessions", "worker_qps"),
        ("references", "sha256"),
    ):
        row = tables[name][0]
        original = row[key]
        row[key] = original + "1"
        reject(replay_tables.replay, tables, refs, prior)
        row[key] = original
    print("Rejected changed call order, timings, answers, counters, session data and report commitments.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measurements", type=Path)
    args = parser.parse_args()
    verify.kit()
    prior = verify.history()
    sources()
    with tempfile.TemporaryDirectory() as tmp:
        refs = fixture(Path(tmp))
    print("Rejected changed Git inputs, patch scope, hunk positions, poll index and query text.")
    if args.measurements:
        mutations(args.measurements, refs, prior)


if __name__ == "__main__":
    main()
