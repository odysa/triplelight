#!/usr/bin/env python3
"""Check the complete synthetic cyclic join matrix and report mean process medians."""
import argparse
from collections import defaultdict
from functools import cache
import hashlib
import json
import math
import re
from pathlib import Path

from check_join_limits import check, require
import cyclic
from prepare import digest
from run import unique_object


def answer(names, rows, count):
    """Encode generated URNs and integer counts directly in canonical bag order."""
    if count:
        columns = ["n"]
        literal = dict(type="literal", datatype="http://www.w3.org/2001/XMLSchema#integer", value=str(len(rows)))
        encoded = [json.dumps([literal], sort_keys=True, separators=(",", ":")).encode()]
    else:
        columns = sorted(names)
        indices = [names.index(name) for name in columns]
        # All generated local names consist of letters, digits and hyphens.
        encoded = sorted(("[" + ",".join('{"type":"uri","value":"urn:' + row[j] + '"}' for j in indices)
                          + "]").encode("ascii") for row in rows)
    h = hashlib.sha256(json.dumps(columns).encode())
    for row in encoded:
        h.update(b"\n")
        h.update(row)
    return [len(encoded), h.hexdigest()]


@cache
def fixture(suite, operation):
    count = operation == "count"
    if suite == "suffix":
        graph, cases = cyclic.suffix_graph(), cyclic.suffix_cases(not count)
    else:
        graph, cases = cyclic.paired_graph(), cyclic.paired_cases()
    h = hashlib.sha256()
    for n, triple in enumerate(graph, 1):
        h.update((triple + "\n").encode("ascii"))
    queries, expected = {}, {}
    for name, body, names, width, rows in cases:
        projection = "(COUNT(*) AS ?n)" if count else " ".join("?" + v for v in names)
        queries[name] = digest(f"SELECT {projection} WHERE {{ {body} }}".encode("ascii"))
        expected[name] = (answer(names, rows, count), 0 if count else 8 * len(rows) * width)
    return h.hexdigest(), n, queries, expected


def verify(data, provenance, wire, suite, operation, mb, threads):
    sha, n, queries, expected = fixture(suite, operation)
    answers = {k: a if size <= mb << 20 else None for k, (a, size) in expected.items()}
    binaries = provenance["binaries"]
    a, b = ("suffix", "count") if (suite, operation) == ("suffix", "count") else ("base", suite)
    policy = dict(cache_mb=32, timeout=20, grace=2, startup_timeout=120,
                  memory_mb=mb, max_rows=100000, max_bytes=32 << 20, expected_triples=n)
    metadata = dict(dataset="synthetic", policy=policy, builder=provenance["builder"]["sha256"],
                    suite=suite, operation=operation, queries=queries, threads=threads, runs=5, system="Linux",
                    binaries={"A": binaries[a], "B": binaries[b]})
    for key, value in metadata.items():
        require(data[key] == value, f"unexpected {key}")
    times = check(data, (sha, n, answers), wire, memory_mb=mb)
    for block in data["blocks"]:
        cpu = block["worker_cpu_s"]
        require(type(cpu) in (float, int) and math.isfinite(cpu) and cpu > 0 and
                type(block["peak_kib"]) is int and block["peak_kib"] > 0, "missing process measurements")
        for row in block["samples"]:
            require(row["wall_ns"] >= row["ids_ns"], "wall timer shorter than ID timer")
            require(type(row["index"]) is int and type(row["start"]) is int, "invalid process sequence")
            if row["status"] == "ok":
                require(type(row["id_rows"]) is int and type(row["typed"][0]) is int, "invalid row count")
            else:
                require("id_rows" not in row, "refusal reported a row count")
    return times


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique_object)


def check_boot(root, records):
    """Bind the same Linux boot to exactly the bytes being compared."""
    require(len(records) == 12, "incomplete boot evidence")
    token = None
    for filename, record in records.items():
        require(Path(filename).name == filename and filename.endswith(".json"), "invalid receipt name")
        require(set(record) == {"boot_sha256", "report_sha256"}, "invalid boot record")
        boot = record["boot_sha256"]
        require(isinstance(boot, str) and re.fullmatch("[0-9a-f]{64}", boot), "invalid boot hash")
        if token is None:
            token = boot
        require(token == boot, "changed boot")
        require(digest((root / filename).read_bytes()) == record["report_sha256"], "changed receipt")


def matrix(root):
    boots = read(root / "boots.json")
    check_boot(root, boots)
    provenance = read(root / "provenance.json")
    workers = provenance["binaries"]
    require(set(workers) == {"base", "suffix", "count", "paired"} and len(set(workers.values())) == 4,
            "expected four distinct workers")
    wires, common, manifests = defaultdict(dict), {}, {}
    for suite in ("suffix", "paired"):
        for operation, mb in (("rows", 1), ("rows", 8), ("count", 1)):
            for threads in (1, 4):
                name = f"{suite}-{operation}-{mb}-{threads}"
                require(name + ".json" in boots, "receipt missing boot evidence")
                data = read(root / (name + ".json"))
                for k in ("kernel", "machine"):
                    require(data[k] and common.setdefault(k, data[k]) == data[k], f"changed {k}")
                manifest = data["manifest_sha256"]
                require(manifests.setdefault(suite, manifest) == manifest, "changed store")
                times = verify(data, provenance, wires[suite, operation], suite, operation, mb, threads)
                yield name, data, times


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipts", type=Path)
    args = parser.parse_args()
    for name, data, times in list(matrix(args.receipts)):
        peaks = [round(b["peak_kib"] / 1024, 2) for b in data["blocks"]]
        print(f"{name} ABBA peaks in MiB {peaks}")
        for case, (a, b) in times.items():
            status = "memory_limit" if data["answers"][case] is None else "ok"
            print(f"{case:20} {status:12} {a:10.3f} {b:10.3f} ms   A/B {a / b:8.2f}")


if __name__ == "__main__":
    main()
