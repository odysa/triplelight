"""One independent HDT cardinality diagnostic for a registered secondary timeout."""
import argparse
import json
from pathlib import Path
import shutil
import signal
import time

from . import java, plan, volume_acquire, volume_checked, volume_comparison, volume_io, volume_plan
from .capture import canonical
from audit_pack import parse, require, same
from prepare import digest


POSITION = 444  # Zero-based in the frozen HDT path schedule.
IDENTITY = "cadd25216d8d6ebba89988459a515668e57348a69986229344f91b951a13f16e"
SOURCE = java.BENCH / "vldb/component_flow/reference/ComponentReference.java"
EVIDENCE = java.RESULTS / "runtime-accounting/component"
TIMEOUT = 130
HEAP = 1280


def assignment():
    record = volume_acquire.registration()
    key = record["roster"][POSITION]
    require(digest(key.encode()) == IDENTITY and key in record["secondary"], "changed assignment")
    folder = volume_io.EVIDENCE
    require(digest((folder / "capture.json").read_bytes()) == volume_checked.RECEIPT, "changed path capture")
    receipt, attempts = volume_comparison.collect(folder, record)
    prior = [r for r in attempts if r["key"] == key]
    require(len(prior) == 1 and prior[0]["phase"] == "secondary" and prior[0]["status"] == "timeout"
            and prior[0]["rows"] is None, "changed earlier attempt")
    worker = {
        "reference": digest(SOURCE.read_bytes()),
        "acquisition": digest(Path(__file__).read_bytes()),
        "jdk": record["jdk"],
        "dependencies": volume_acquire.PIN,
    }
    specification = dict(
        format="component-reference-v1", ordinal=POSITION, id_sha256=IDENTITY, worker=worker,
        graph=receipt["graph"], diagnostic=volume_checked.RECEIPT, previous_timeout=prior[0]["metrics"],
        previous_seconds=record["limits"]["secondary_seconds"], query_seconds=90,
        java_seconds=TIMEOUT, heap_mib=HEAP, cache_entries=0, max_shared=(1 << 27) - 1,
        **{k: record["limits"][k] for k in ("processors", "searches", "visits", "discoveries", "live")},
    )
    return record, key, specification


def frozen():
    record, key, specification = assignment()
    require(same(parse((EVIDENCE / "reference-plan.json").read_bytes()), specification),
            "unregistered worker or limits")
    return record, key, specification


def inputs(source):
    record, key, specification = frozen()
    cases = volume_plan.selected(source)
    for names, field in ((volume_plan.PATHS, "all_input_sha256"), (record["roster"], "selected_input_sha256")):
        require(digest(plan.payload(cases, names)) == record[field], "changed SELECT corpus")
    return key, specification, plan.payload(cases, [key])


def compile_worker(tool, output):
    require(volume_io.version() == volume_acquire.registration()["jdk"], "different Java release")
    runtime = volume_io.compile_volume(tool, output)
    java.execute(output, "worker", [
        "javac", "-J-XX:ActiveProcessorCount=1", "-J-XX:+UseSerialGC", "--release", "17",
        "-cp", runtime[-1], "-d", output / "classes", SOURCE,
    ])
    runtime[runtime.index("-Xmx768m")] = f"-Xmx{HEAP}m"
    return runtime


def decode(raw, graph):
    require(raw.count(b"\n") == 1 and raw.endswith(b"\n"), "one complete record required")
    tokens = raw.decode("ascii").split()
    require(raw == (" ".join(tokens) + "\n").encode(), "noncanonical numeric record")
    tag, status, left, right, answer, shared, *fields = tokens
    require(tag == "C" and status in volume_io.REVISIT | {"count", "overflow", "frontier", "terms", "dictionary"},
            "invalid outcome")
    size = java.numeric(shared)
    if graph is not None:
        require(size == graph["shared"], "unexpected dictionary size")
    metrics = volume_io.performance(fields, status)
    require(metrics["hits"] == metrics["writes"] == metrics["lookups"] == 0, "unexpected memoization")
    if status == "count":
        x, y, n = map(java.numeric, (left, right, answer))
        require(size < 1 << 27 and x * y == n and x < 1 << 63 and y < 1 << 63,
                "incorrect integer product")
        require(metrics["traversals"] == 1 and metrics["discoveries"] >= 1, "missing anchored traversal")
        # One traversal and one outgoing scan per discovered vertex. Every
        # new vertex needs a matched edge. A chain with y pairs must have
        # edge counts b,c with bc >= y and hence (b+c)^2 >= 4y.
        d = metrics["discoveries"]
        available = metrics["visits"] - x - (d - 1)
        require(metrics["peak_live"] == d and metrics["searches"] <= 2 * d + 2
                and available >= 0 and available * available >= 4 * y, "impossible work count")
        if graph is not None:
            require(x <= graph["triples"] and y <= graph["triples"] ** 2, "impossible factors")
    else:
        require(left == right == answer == "-", "partial count on refusal")
        require(status != "dictionary" or size >= 1 << 27, "spurious dictionary refusal")
        x = y = n = None
    return dict(status=status, anchored=x, chain=y, rows=n, activity=metrics)


def capture(raw, specification):
    return dict(plan_sha256=digest(canonical(specification)), output_sha256=digest(raw),
                result=decode(raw, specification["graph"]))


def verify(directory):
    _, _, spec = frozen()
    derived = capture((directory / "reference.out").read_bytes(), spec)
    require(same(derived, parse((directory / "reference.json").read_bytes())), "different capture")
    return derived


def checked_graph(store, index, seconds):
    # Limit the sequential file identity pass separately. The child deadline
    # in acquire() also kills and reaps a JVM that overruns its allocation.
    def expired(*_):
        raise TimeoutError("graph identity deadline")

    previous = signal.signal(signal.SIGALRM, expired)
    try:
        signal.setitimer(signal.ITIMER_REAL, seconds)
        return java.graph_args(store, index)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def acquire(source, tool, store, index, output, stop):
    output.mkdir(mode=0o700)
    start = time.monotonic()

    def note(stage, **data):
        with (output / "private.jsonl").open("ab") as log:
            log.write(canonical(dict(stage=stage, elapsed=round(time.monotonic() - start, 3), **data)))

    def remaining():
        require(shutil.disk_usage(output).free > (15 << 30), "insufficient scratch headroom")
        seconds = stop - time.time()
        require(seconds >= 2, "stop time reached")
        return seconds

    stage = "prepare"
    try:
        note(stage, stop=stop)
        remaining()
        key, specification, payload = inputs(source)
        command = [*compile_worker(tool, output), "ComponentReference"]
        require(java.execute(output, "syntax", command, payload) == b"ready\n", "unexpected syntax")
        stage = "files"
        note(stage, key=key, query_sha256=digest(payload))
        base, tail = checked_graph(store, index, remaining())
        stage = "acquire"
        note(stage)
        raw = java.execute(output, "reference", [*command, *base, "mapped", *tail], payload,
                           timeout=min(TIMEOUT, remaining()))
        stage = "decode"
        value = capture(raw, specification)
        with (output / "reference.json").open("xb") as file:
            file.write(canonical(value))
        summary = verify(output)
        note("closed", status=summary["result"]["status"])
    except BaseException as exc:
        note("failed", operation=stage, error=type(exc).__name__)
        raise
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    subs.add_parser("plan")
    subs.add_parser("verify").add_argument("directory", type=Path)
    run = subs.add_parser("acquire")
    for name in ("source", "tool", "store", "index", "output"):
        run.add_argument(name, type=Path)
    run.add_argument("--stop", type=int, required=True, help="last Unix second for acquisition")
    args = parser.parse_args()
    if args.action == "plan":
        value = assignment()[2]
    elif args.action == "verify":
        value = verify(args.directory)
    else:
        value = acquire(args.source, args.tool, args.store, args.index, args.output, args.stop)
    print(json.dumps(value, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
