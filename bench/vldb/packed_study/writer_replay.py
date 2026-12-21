#!/usr/bin/env python3
"""Bounded writer forecasts from an authenticated journal or a marked synthetic stress trace."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import time

import buffer_audit
from output_schedule import POOL, SLOTS
from pos_stream import WD_ROWS, digest, host
from stream_certificate import SCENARIOS, require

ARMS = ("inline", *SCENARIOS)
VECTORS = ("adjacent", "preserve", "first", "dyadic", "deferred", "pages")
VERSION = "pos-writer-forecast-v1"
SCHEMA = {
    "scalar": ("accepted", "original", "slots", "runs", "inserted", "moved"),
    "bound": ("chains", "capacity", "price", "value", "scale", "lower", "rounds", "peak"),
    "pool": ("runs", "direct", "pressure", "oversized", "inserted", "granted",
             "peak_active", "peak_pages"),
    "gather": ("swaps", "stationary", "moved"),
    "vector": ("views", "longest", "batches"),
}


def fields(event, kind, arm, mode=None):
    prefix = f"output_{kind} scenario={arm} "
    if mode:
        prefix += f"mode={mode} "
    require(event.startswith(prefix), "unexpected forecast record")
    tokens = event[len(prefix):].split()
    keys = SCHEMA[kind]
    require(len(tokens) == len(keys), "incomplete forecast")
    result = {}
    for key, token in zip(keys, tokens):
        name, value = token.split("=")
        require(key == name and value.isdecimal(), "bad forecast field")
        result[key] = int(value)
    return result


def validate(row, blocks):
    auto, bound, pool, gather = (row[k] for k in ("scalar", "bound", "pool", "gather"))
    scale = 1 << 32
    require(auto["slots"] in (0, *SLOTS) and auto["accepted"] in (0, 1)
            and auto["runs"] <= auto["original"] <= blocks
            and bound["lower"] <= auto["runs"], "invalid equal-slot result")
    require(bound["scale"] == scale and bound["price"] <= 2*scale//POOL
            and bound["rounds"] <= 16 and bound["peak"] <= 18000
            and bound["chains"] <= bound["capacity"]
            and bound["lower"] == max(bound["capacity"], -(-bound["value"]//scale)),
            "invalid retention certificate")
    require(pool["runs"] == bound["chains"] + pool["pressure"] + pool["oversized"]
            and bound["lower"] <= pool["runs"] <= blocks and pool["peak_pages"] <= 496
            and pool["peak_active"] <= 96 and pool["direct"] <= pool["runs"],
            "invalid pooled forecast")
    spans = 2*(pool["runs"]-pool["direct"])
    grants = pool["granted"]
    require(spans <= grants and pool["inserted"] <= grants*512 <= pool["inserted"]+511*spans
            and gather["moved"] == gather["swaps"]*1024
            and gather["swaps"] <= grants and gather["stationary"] <= spans,
            "incorrect movement accounting")
    for mode, v in row["vectors"].items():
        require(spans <= v["views"] <= grants and v["longest"] <= min(496, v["views"])
                and spans <= v["batches"] <= spans+(v["views"]-spans)//64
                and (v["batches"] == spans) == (v["longest"] <= 64)
                and (mode != "pages" or v["views"] == grants), "invalid vector forecast")


def parse(raw, rows):
    lines = raw.splitlines()
    require(len(lines) == len(ARMS)*(len(VECTORS)+4), "wrong forecast length")
    events = iter(lines)
    report = {}
    for name in ARMS:
        row = {kind: fields(next(events), kind, name)
               for kind in ("scalar", "bound", "pool", "gather")}
        row["vectors"] = {m: fields(next(events), "vector", name, m) for m in VECTORS}
        validate(row, (rows+255)//256)
        report[name] = row
    return report


def synthetic(rows, chains=96):
    """Round-robin 512-byte payloads across ascending chains. No graph or dictionary."""
    blocks = (rows+255)//256
    require(0 < blocks <= 1 << 23 and chains > 0 and (rows % 256 == 0 or rows % 256 >= 21),
            "unsupported synthetic geometry")
    run = (blocks + chains-1)//chains
    record = bytearray()
    for i in range(run):
        for rank in range(i, blocks, run):
            record.extend((rank | (512 << 23)).to_bytes(8, "little"))
            if len(record) == buffer_audit.CHUNK:
                yield bytes(record)
                record.clear()
    if record:
        yield bytes(record)


def forecast(exe, rows, data, option="--writers"):
    source = sha256()
    size = 0
    machine = host()
    start = time.monotonic_ns()
    flags = option if isinstance(option, tuple) else (option,)
    with subprocess.Popen([exe, str(rows), *flags], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as job:
        for part in data:
            source.update(part)
            size += len(part)
            job.stdin.write(part)
        job.stdin.close()
        raw = job.stdout.read(buffer_audit.LOG_LIMIT + 1)
        if len(raw) > buffer_audit.LOG_LIMIT:
            job.kill()
        _, status, usage = os.wait4(job.pid, 0)
        job.returncode = os.waitstatus_to_exitcode(status)
    elapsed = time.monotonic_ns() - start
    require(not job.returncode and len(raw) <= buffer_audit.LOG_LIMIT, "forecast worker failed")
    require(size == 8*((rows+255)//256), "incorrect forecast input length")
    scale = 1024 if machine["system"] == "Linux" else 1
    return dict(version=VERSION, raw=raw.decode("ascii"), rows=rows,
                input_bytes=size, input_sha256=source.hexdigest(), host=machine,
                binary_sha256=digest(exe.read_bytes()), peak_rss_bytes=usage.ru_maxrss*scale,
                wall_ns=elapsed, user_s=usage.ru_utime, sys_s=usage.ru_stime,
                block_in=usage.ru_inblock, block_out=usage.ru_oublock)


def run(exe, directory):
    if directory is None:
        record = forecast(exe, WD_ROWS, synthetic(WD_ROWS))
        record["graph"] = "synthetic-96x512"
    else:
        source = json.loads((directory / "receipt.json").read_bytes())
        proof = buffer_audit.verify(directory, exe, None)
        rows = source["snapshot"]["rows"]
        stream = buffer_audit.unpack(directory / "frames.gz", buffer_audit.geometry(source["snapshot"]))
        record = forecast(exe, rows, stream)
        require(record["input_sha256"] == source["journal"]["raw"]["sha256"], "journal changed")
        record["graph"] = source["graph"]
        record["verified_lines"] = proof["verified_lines"]
        arms = parse(record["raw"], rows)
        for name, event in zip(SCENARIOS, proof["choices"], strict=True):
            fixed = arms[name]["scalar"]
            require(event == f"pos_choice scenario={name} slots={fixed['slots']} runs={fixed['runs']}",
                    "changed equal-slot choice")
    if directory is None:
        parse(record["raw"], record["rows"])
    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("output", type=Path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--journal", type=Path)
    source.add_argument("--synthetic", action="store_true")
    args = parser.parse_args()
    with args.output.open("x") as output:
        try:
            result = run(args.executable.resolve(strict=True), args.journal)
        except Exception as exc:
            json.dump(dict(failure=type(exc).__name__), output)
            raise
        json.dump(result, output, indent=2)
