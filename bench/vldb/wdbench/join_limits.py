#!/usr/bin/env python3
"""Exercise joins, exact answer bags and memory refusals on invented triples."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import resource
import subprocess
from types import SimpleNamespace

import anchor
from prepare import digest
from run import canonical, check_body
from worker import session


def cases():
    """Label, input rows, distinct bound keys, extra nonmatching triples, fan-out."""
    return [
        ("merge", 8192, 1, 8192, 128),
        ("hash", 16384, 2, 16384, 32),
        ("cursor", 2048, 1, 4608, 128),
        ("sorted", 16384, 2, 33792, 32),
    ]


def triples():
    for i in range(4096):
        yield f"<urn:l{i}> <urn:left> <urn:key> ."
    for n in (0, 3, 128):
        for i in range(8192):
            yield f"<urn:r{i}> <urn:p{n}> <urn:r{i if i < n else i + 1}> ."
    for i in range(16384):
        yield f"<urn:dense{i:05}> <urn:dense> <urn:key{i:05}> ."
        yield f"<urn:key{i:05}> <urn:attached> <urn:v{i:05}> ."
    for n in (128, 1):
        for i in range(2048):
            yield f"<urn:g{i}> <urn:seed{n}> <urn:root{n}> ."
        for j in range(n):
            yield f"<urn:root{n}> <urn:edge> <urn:out{j}> ."
    for label, rows, keys, misses, fanout in cases():
        for i in range(rows):
            yield f"<urn:l{i:05}> <urn:{label}> <urn:k{i % keys}> ."
        for n in [fanout, 1]:
            for i in range(misses):
                yield f"<urn:d{i}> <urn:{label}{n}> <urn:miss> ."
            for key in range(keys):
                for j in range(n):
                    yield f"<urn:k{key}> <urn:{label}{n}> <urn:v{j}> ."


def expected(variables, values):
    rows = [{k: {"type": "uri", "value": "urn:" + v} for k, v in zip(variables, row, strict=True)}
            for row in values]
    body = {"head": {"vars": list(variables)}, "results": {"bindings": rows}}
    return canonical(json.dumps(body).encode(), False)


def workload():
    for n in (0, 128, 3):
        query = f"SELECT ?x ?y WHERE {{ ?x <urn:left> <urn:key> . ?y <urn:p{n}> ?y }}"
        values = ((f"l{i}", f"r{j}") for i in range(4096) for j in range(n))
        answer = None if n == 128 else expected("xy", values)
        yield f"equal{n}", query.encode(), set("xy"), answer
    query = b"SELECT ?x ?k ?v WHERE { ?x <urn:dense> ?k . ?k <urn:attached> ?v }"
    values = ((f"dense{i:05}", f"key{i:05}", f"v{i:05}") for i in range(16384))
    yield "dense", query, set("xkv"), expected("xkv", values)
    for n in (128, 1):
        query = f"SELECT ?x ?k ?p ?v WHERE {{ ?x <urn:seed{n}> ?k . ?k ?p ?v }}"
        values = ((f"g{i}", "root1", "edge", "out0") for i in range(2048))
        answer = expected("xkpv", values) if n == 1 else None
        yield f"generic{n}", query.encode(), set("xkpv"), answer
    for label, rows, keys, _, fanout in cases():
        for n in [fanout, 1]:
            query = f"SELECT ?x ?k ?v WHERE {{ ?x <urn:{label}> ?k . ?k <urn:{label}{n}> ?v }}"
            values = ((f"l{i:05}", f"k{i % keys}", "v0") for i in range(rows))
            answer = expected("xkv", values) if n == 1 else None
            yield f"{label}{n}", query.encode(), set("xkv"), answer


MEMBERS = (("large", 49152), ("dense", 16384), ("duplicates", 16384), ("sparse", 4096))


def subject(name, index):
    if name == "sparse":
        return 64 * index + index % 2
    return index // 2 if name == "duplicates" else index


def member_triples():
    for name, n in MEMBERS:
        for i in range(n):
            yield f"<urn:s{subject(name, i):06}> <urn:attr{name}> <urn:x{i:06}> ."
        # The attribute side is always smaller. Both unary orientations
        # admit even-numbered subjects and share no triple with each other.
        size = 32 * n if name == "sparse" else 3 * n // 2
        for key in range(0, 2 * size, 2):
            yield f"<urn:s{key:06}> <urn:filter{name}> <urn:key> ."
            yield f"<urn:key> <urn:other{name}> <urn:s{key:06}> ."


def membership():
    for name, n in MEMBERS:
        values = ((f"s{key:06}", f"x{i:06}") for i in range(n)
                  if (key := subject(name, i)) % 2 == 0)
        answer = expected("sx", values)
        for order, tail in (("pos", f"?s <urn:filter{name}> <urn:key>"),
                            ("spo", f"<urn:key> <urn:other{name}> ?s")):
            query = f"SELECT ?s ?x WHERE {{ ?s <urn:attr{name}> ?x . {tail} }}"
            yield f"{order}-{name}", query.encode(), set("sx"), answer


def peak(proc):
    status = Path(f"/proc/{proc.pid}/status")
    match = re.search(r"^VmHWM:\s+(\d+) kB$", status.read_text(), re.M) if status.exists() else None
    return int(match[1]) if match else None


def exercise(binary, args, scenarios, runs, signatures):
    samples = []
    with session("ids", binary, args) as worker:
        for index in range(-2, runs):
            for label, query, variables, expected in scenarios:
                sample, body = worker.ask(query)
                if expected is None:
                    if sample["status"] != "memory_limit" or body is not None:
                        raise RuntimeError(f"{label}: expected memory_limit")
                else:
                    if sample["status"] != "ok" or body is None:
                        raise RuntimeError(f"{label}: expected complete answer")
                    checked = check_body(body, variables, args.max_rows, sample["id_rows"])
                    if checked.get("typed") != expected:
                        raise RuntimeError(f"{label}: incorrect typed answer")
                    wire = digest(body)
                    if wire != signatures.setdefault(label, wire):
                        raise RuntimeError(f"{label}: changed response bytes")
                    sample.update(typed=expected, wire_sha256=wire)
                if sample["start"] != 1:
                    raise RuntimeError("worker restarted")
                samples.append(dict(case=label, index=index, **sample))
        return dict(peak_kib=peak(worker.proc), samples=samples)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--builder", type=Path, required=True, help="triplelight release executable")
    parser.add_argument("--baseline", type=Path, required=True, help="wdbench-ids baseline")
    parser.add_argument("--candidate", type=Path, required=True, help="wdbench-ids candidate")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--suite", choices=("expansion", "membership", "anchor"), default="expansion")
    parser.add_argument("--memory-mb", type=int, choices=(1, 8, 64), default=1)
    args = parser.parse_args()
    allowed = {"expansion": (1,), "membership": (1, 8), "anchor": (1, 64)}
    if args.memory_mb not in allowed[args.suite]:
        parser.error(f"{args.suite} accepts MiB budgets {allowed[args.suite]}")
    if args.runs < 1:
        parser.error("provide at least one measured iteration")
    out = args.output
    out.mkdir()
    source, store = out / "data.nt", out / "store"
    records = {"expansion": triples, "membership": member_triples, "anchor": anchor.triples}[args.suite]()
    with source.open("x", encoding="ascii") as target:
        for count, triple in enumerate(records, 1):
            print(triple, file=target)
    subprocess.run([args.builder, "build-disk", source, store, "--build-external"], check=True)
    controls = SimpleNamespace(
        store=store, cache_mb=32, timeout=20, grace=2, startup_timeout=120,
        memory_mb=args.memory_mb, max_rows=100000, max_bytes=32 << 20, expected_triples=count,
    )
    binaries = {"A": args.baseline.resolve(), "B": args.candidate.resolve()}
    refusals = set()
    if args.suite == "anchor":
        scenarios, refusals = anchor.workload(expected, args.memory_mb)
    elif args.suite == "membership":
        scenarios = sorted(membership(), key=lambda case: case[0].split("-")[0])
        if args.memory_mb == 1:
            refusals = {"pos-large", "spo-large"}
    else:
        scenarios = list(workload())
    baseline = [(tag, query, variables, None if tag in refusals else answer)
                for tag, query, variables, answer in scenarios]
    signatures = {}
    boot = Path("/proc/sys/kernel/random/boot_id")
    receipt = dict(
        dataset="synthetic", builder=digest(args.builder.read_bytes()), input_sha256=digest(source.read_bytes()),
        manifest_sha256=digest((store / "MANIFEST").read_bytes()),
        binaries={key: digest(path.read_bytes()) for key, path in binaries.items()},
        policy={k: v for k, v in vars(controls).items() if k != "store"},
        suite=args.suite, answers={name: answer for name, _, _, answer in scenarios},
        baseline_overrides={tag: None for tag in sorted(refusals)},
        boot=boot.read_text().strip() if boot.exists() else None,
        system=platform.system(), kernel=platform.release(), machine=platform.machine(),
        threads=os.environ.get("RAYON_NUM_THREADS"), runs=args.runs, blocks=[],
    )
    for key in "ABBA":
        if digest(binaries[key].read_bytes()) != receipt["binaries"][key]:
            raise RuntimeError("worker changed")
        before = resource.getrusage(resource.RUSAGE_CHILDREN)
        block = exercise(binaries[key], controls, baseline if key == "A" else scenarios, args.runs, signatures)
        after = resource.getrusage(resource.RUSAGE_CHILDREN)
        seconds = (after.ru_utime - before.ru_utime) + (after.ru_stime - before.ru_stime)
        receipt["blocks"].append(dict(binary=key, worker_cpu_s=seconds, **block))
    if receipt["boot"] and boot.read_text().strip() != receipt["boot"]:
        raise RuntimeError("boot changed")
    with (out / "measurements.json").open("x") as target:
        json.dump(receipt, target, indent=2)
        target.write("\n")


if __name__ == "__main__":
    main()
