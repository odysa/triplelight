#!/usr/bin/env python3
"""Bind one raw result-interface job to its pinned requests, references and worker lifetimes."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import re

from audit_pack import ABORTS, FAILURES, encoded, parse, require, same, segments, sha, uint
import owned_releases as releases
from owned_protocol import CACHE, CGROUP, Design, fingerprint, revision
from prepare import digest
from run import compare

IDENTITY = {"revision", "driver", "binary_sha256", "boot_sha256", "kernel", "machine", "started_ns"}
GAUGES = {"current_bytes", "peak_bytes", "file_bytes", "anon_bytes", "hwm_bytes", "rss_bytes"}
COUNTERS = {"cpu_usec", "pgmajfault", "read_bytes", "write_bytes", "oom", "oom_kill", "max_events"}


def design(manifest):
    deployed = manifest["format"] == releases.FORMAT
    lexical = deployed and manifest["panel"]["settings"].get("contrast") == "lexical"
    d = Design(*(manifest[k] for k in ("suite", "mode", "policy")), lexical=lexical)
    hashes = manifest["query_sha256"]
    expected = d.contract(hashes)
    if deployed:
        expected = releases.bind(expected, manifest["panel"])
        identity = IDENTITY - {"revision", "binary_sha256"}
    else:
        require(sha(manifest["binary_sha256"]) and revision(manifest["revision"]), "worker identity")
        identity = IDENTITY
    require(manifest.keys() == expected.keys() | identity and all(same(manifest[k], v) for k, v in expected.items()),
            "protocol drift")
    require(sha(manifest["boot_sha256"]) and revision(manifest["driver"]) and uint(manifest["started_ns"], 1)
            and all(re.fullmatch(r"[\w.+-]{1,100}", manifest[k], flags=re.ASCII)
                    for k in ("machine", "kernel")), "wrong release or machine")
    return d, d.questions(hashes)


def metrics(values, delta):
    suffix = "_delta" if delta else ""
    optional = {"hwm_bytes", "rss_bytes"} | {k + suffix for k in
               (COUNTERS if delta else ("read_bytes", "write_bytes", "pgmajfault"))}
    require(values.keys() == GAUGES | {k + suffix for k in COUNTERS}
            and all(uint(v) or (k in optional and v is None) for k, v in values.items()), "invalid resource record")
    require(values["peak_bytes"] > 0 and ((values["hwm_bytes"] is None) == (values["rss_bytes"] is None)),
            "worker peak or process memory")


def exit_code(code):
    return code is None or (type(code) is int and -255 <= code <= 255)


def lifetimes(leaves, rows, mode):
    for leaf in leaves:
        require(leaf.keys() == {"mode", "start", "reason", "worker_exit", "controls", "ready", "final"}
                and leaf["mode"] == mode and exit_code(leaf["worker_exit"]), "wrong worker exit")
        for key in ("ready", "final"):
            metrics(leaf[key], False)
        final = leaf["final"]
        require((leaf["reason"] == "worker_oom") == bool(final["oom_kill"]), "unbound worker kill")
    segments(leaves, rows, CGROUP)
    require(len(leaves) == rows[-1]["start"], "missing worker segment")


def attempt(row, mode, limit, reference, settings=None, binary=None):
    clock = mode + "_ns"
    fields = {"index", "arm", "repeat", "case", "start", "cgroup", "status", "wall_ns", "origins", "reference"}
    if settings is not None:
        require(row.get("settings_sha256") == releases.checksum(settings), "worker settings changed")
        fields.add("settings_sha256")
    if binary is not None:
        require(row.get("worker_sha256") == binary, "running worker changed")
        fields.add("worker_sha256")
    numeric = {clock, "startup_ns", "bytes"}
    if mode == "http":
        numeric.update(("observed_rows", "http_status"))
    else:
        count = "id_rows" if mode == "ids" else "owned_rows"
        numeric.add(count)
    require(fields <= row.keys() <= fields | numeric | {"aborted", "worker_exit", "typed"}
            and all(uint(row[k]) for k in numeric & row.keys()) and uint(row["wall_ns"], 1), "invalid record")
    metrics(row["cgroup"], True)
    status, aborted = row["status"], row.get("aborted", False)
    require(type(aborted) is bool and aborted == ("worker_exit" in row)
            and exit_code(row.get("worker_exit")) and (not aborted or status in ABORTS)
            and (aborted or status not in ABORTS - {"oversized_bytes"}), "wrong abort status")
    if "bytes" in row:
        require(0 < row["bytes"] <= limit["max_bytes"], "body outside acceptance bound")
    if clock in row:
        require(row[clock] <= row["wall_ns"], "result clock outside wall interval")
    if status == "ok":
        require(fingerprint(row["typed"], limit["max_rows"]) and "bytes" in row and uint(row.get(clock), 1)
                and not {"observed_rows", "http_status", "aborted"} & row.keys(), "invalid typed completion")
        if mode != "http":
            require(row[count] == row["typed"][0], "embedded count disagrees with body")
    else:
        require(status in FAILURES and "typed" not in row, "partial answer claim")
    origins, answer = reference
    require(row["origins"] == origins and row["reference"] == compare(row, answer), "incorrect comparison")


def lines(values):
    return b"".join((json.dumps(x, separators=(",", ":")) + "\n").encode() for x in values)


def audit(job):
    """Recompute all frozen slots and raw file hashes, retaining incomplete and unequal answers."""
    require(job.keys() == {"manifest", "workers", "samples", "complete"}, "unexpected archive fields")
    m, workers, rows, final = (job[k] for k in ("manifest", "workers", "samples", "complete"))
    d, answers = design(m)
    hashes = {"manifest.json": digest(encoded(m)), "samples.jsonl": digest(lines(rows))}
    per_worker = len(answers) * m["repeats"]
    require(len(rows) == len(m["schedule"]) * per_worker and len(workers) == len(m["schedule"]),
            "missing or extra assignments")
    for index, (arm, worker) in enumerate(zip(m["schedule"], workers)):
        require(worker.keys() == ({"cgroups", "residency"} if d.suite in CACHE else {"cgroups"}), "worker evidence")
        if d.suite in CACHE:
            events = worker["residency"]
            require(1 <= len(events) <= 3 and all(uint(v) for v in events) and all(events[:-1])
                    and (not events[-1] or len(events) == 3), "invalid eviction protocol")
            hashes[f"worker-{index}/residency.json"] = digest(encoded(events))
        block = rows[index * per_worker:(index + 1) * per_worker]
        hashes[f"worker-{index}/cgroups.jsonl"] = digest(lines(worker["cgroups"]))
        start = 0
        launch = True
        slots = ((k, r) for k in answers for r in range(m["repeats"]))
        for row, (key, repeat) in zip(block, slots):
            start += launch
            require(same([row[k] for k in ("index", "arm", "repeat", "case", "start")],
                         [index, arm, repeat, key, start]) and launch == ("startup_ns" in row), "wrong request slot")
            settings = m["settings"][arm] if launch and m["format"] == releases.FORMAT else None
            binary = releases.startup_binary(m["panel"], arm, d.mode) if settings is not None else None
            attempt(row, d.mode, m["limits"], answers[key], settings, binary)
            launch = row.get("aborted", False)
        lifetimes(worker["cgroups"], block, d.mode)
    total = sum(r["wall_ns"] + r.get("startup_ns", 0) for r in rows)
    require(final.keys() == {"sha256", "ended_ns", "elapsed_ns"} and hashes == final["sha256"]
            and uint(final["ended_ns"], m["started_ns"]) and uint(final["elapsed_ns"], total),
            "archive identity or run interval")
    return job


def read(directory):
    def read_lines(path):
        return [parse(s) for s in path.read_bytes().splitlines()]

    manifest = parse((directory / "manifest.json").read_bytes())
    complete = parse((directory / "complete.json").read_bytes())
    paths = {str(p.relative_to(directory)): p for p in directory.rglob("*") if p.is_file()}
    require(paths.keys() == complete["sha256"].keys() | {"complete.json"}
            and all(digest(paths[k].read_bytes()) == v for k, v in complete["sha256"].items()), "changed files")
    workers = []
    for index in range(len(manifest["schedule"])):
        folder = directory / f"worker-{index}"
        item = {"cgroups": read_lines(folder / "cgroups.jsonl")}
        if (folder / "residency.json").exists():
            item["residency"] = parse((folder / "residency.json").read_bytes())
        workers.append(item)
    return audit(dict(manifest=manifest, complete=complete, samples=read_lines(directory / "samples.jsonl"),
                      workers=workers))


def load(path):
    return read(path) if path.is_dir() else audit(parse(gzip.decompress(path.read_bytes())))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--pack", type=Path, help="write a new public .json.gz archive")
    args = parser.parse_args()
    job = load(args.input)
    if args.pack:
        with args.pack.open("xb") as stream:
            with gzip.GzipFile(fileobj=stream, filename="", mode="wb", mtime=0) as zipped:
                zipped.write(encoded(job))
    counts = Counter(row["reference"] for row in job["samples"])
    statuses = Counter(row["status"] for row in job["samples"])
    print(json.dumps(dict(statuses=statuses, comparisons=counts), sort_keys=True))
    return int(bool(counts["mismatch"] or statuses["invalid_answer"]))


if __name__ == "__main__":
    raise SystemExit(main())
