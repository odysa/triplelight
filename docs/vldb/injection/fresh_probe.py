"""Replay the 48 fresh-expression controls on one CLI or a release worker suite."""
import argparse
import json
from pathlib import Path

from . import fresh_terms, matrix, matrix_probe, mutations
from ..cardinality import volume_probe
from ..cardinality.capture import canonical
from audit_pack import require
from prepare import digest

PIN = "d28499585033c0d0694c3d7c62cdaf8ce10afb145778d326eafdef556bc2a734"


def replay(work, binary=None, release=None):
    items = list(fresh_terms.queries())
    require(digest(canonical(items)) == PIN, "changed expressions")
    if binary:
        data = b""
        work.mkdir()
        path = work / "empty.nt"
        path.write_bytes(data)
        engine = dict(binary=digest(binary.read_bytes()))
        answers = {"memory": (mutations.native(binary, path, q) for _, q, _ in items)}
    else:
        data = matrix.GRAPH_BYTES
        revision, binaries = volume_probe.verified(release)
        env = volume_probe.build(release, work, data)
        engine = dict(revision=revision, binaries=binaries, limits=volume_probe.LIMITS)
        texts = [s for _, s, _ in items]
        answers = {name: volume_probe.worker_replies(name, release / exe, work, env, len(matrix.GRAPH), texts)
                   for name, exe in volume_probe.MODES.items()}
    results = {}
    for name, replies in answers.items():
        rows = {item[0]: matrix_probe.observe(item, *reply)
                for item, reply in zip(items, replies, strict=True)}
        summary = matrix_probe.tally(rows)
        require(matrix_probe.archives(summary, items) == rows, "changed records")
        results[name] = summary
    return dict(queries_sha256=PIN, graph_sha256=digest(data), engine=engine, results=results)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("scratch", type=Path)
    option = args.add_mutually_exclusive_group(required=True)
    option.add_argument("--binary", type=Path)
    option.add_argument("--release", type=Path)
    options = args.parse_args()
    cli = options.binary.resolve() if options.binary else None
    packet = replay(options.scratch, cli, options.release)
    print(json.dumps(packet, indent=2, sort_keys=True))
