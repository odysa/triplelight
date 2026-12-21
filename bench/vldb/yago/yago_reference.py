"""Run the frozen language and reachability probes against independent external stores."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

from yago_cases import cases, encoded, template
from yago_graph import OX, SCALES
from yago_source import require

sys.path.insert(1, str(Path(__file__).resolve().parents[1] / "sp2"))
from prepare import digest
from reference import Reference, TIMEOUT, subjects
from runtime import DeadlineExceeded, controls, options, session
from run_queries import canonical

HEAP = "-Xmx1536m"


def query_file(directory, probes=None):
    path = directory / "queries.json"
    payload = encoded(cases() if probes is None else probes)
    if not path.exists():
        directory.mkdir(exist_ok=True)
        path.write_bytes(payload)
    require(path.read_bytes() == payload, "queries changed")
    return sha256(payload).hexdigest()


def observe(command, count, probes=None):
    limits = options(count, TIMEOUT)
    with controls({}), session("ref", command, limits, Reference) as worker:
        blocked = None
        for label, text in (cases() if probes is None else probes).items():
            record = template(label, text)
            if blocked:
                yield dict(record, status="blocked", reason=blocked)
                continue
            try:
                result, body = worker.ask(text.encode())
            except (RuntimeError, OSError, DeadlineExceeded, TimeoutError) as exc:
                blocked = type(exc).__name__
                yield dict(record, status="startup_failure", reason=blocked)
                continue
            result.pop("ref_rows", None)
            if result["status"] == "ok":
                try:
                    result["typed"] = canonical(body, record["ordered"])
                    result["body_sha256"] = sha256(body).hexdigest()
                except (ValueError, KeyError, TypeError, AttributeError) as exc:
                    result.update(status="invalid_response", reason=type(exc).__name__)
            yield dict(record, **result)


def run(root, java, scale, *, directory=None, probes=None):
    import pyoxigraph as ox
    require(ox.__version__ == OX, "wrong PyOxigraph")
    source = root / (scale + ".nt")
    graph = json.loads((root / "manifest.json").read_bytes())["graphs"][scale]
    require(digest(source) == graph["sha256"], "graph changed")
    directory = directory or root / scale
    frozen = query_file(directory, probes)
    metadata, commands = subjects(java, source, source)
    metadata["jvm"] = [HEAP, *metadata["jvm"][1:]]
    commands["arq"][1] = HEAP
    for key, command in commands.items():
        with (directory / (key + ".jsonl")).open("x") as out:
            header = dict(nt=graph["sha256"], triples=graph["triples"], queries_sha256=frozen,
                          engine=key, metadata=metadata, supervisor_seconds=TIMEOUT + 2)
            print(json.dumps(header, sort_keys=True), file=out, flush=True)
            for row in observe(command, graph["triples"], probes):
                print(json.dumps(row, sort_keys=True), file=out, flush=True)
                print(scale, key, row["label"], row["status"], row.get("typed", ["-"])[0], flush=True)
    require(digest(source) == graph["sha256"], "graph changed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("java", type=Path)
    parser.add_argument("scale", choices=SCALES)
    args = parser.parse_args()
    run(args.root, args.java, args.scale)
