#!/usr/bin/env python3
"""Pin one immutable four-order snapshot, run the no-write POS audit, then verify its receipt."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import subprocess
import time

from stream_certificate import BUDGET, parse, require

REVISION = "b9fda48ccb614179e32296be0e5f138c94e5267a"
VERSION = "pos-stream-v1"
# bench/results/vldb-wave48/import.json
WD = "derived-55-v1"
WD_MANIFEST = "6dba55f253a8fb23b1c81c0dde2050990ecae31d50756dab6e30b28be495d202"
WD_FILES = {"MANIFEST": 170, "dictionary.unified": 3086177252, "spo": 7716328826,
            "pso": 5695211725, "pos": 4723253938, "osp": 5230626183}
WD_ROWS = 1_253_567_798
WD_PREDICATES = 8_604
CONTROLS = ("synthetic-v5", "synthetic-v6", "sp2-v6", "citations-v6",
            "ontology-v6", "compact-v6")
FILES = ("dictionary.unified", "spo", "pso", "pos", "osp")


def digest(data):
    return sha256(data).hexdigest()


def inventory(path):
    manifest = (path / "MANIFEST").read_bytes()
    require(len(manifest) == 170 and manifest[:10] == b"RDFSNAP6\x1d\x00",
            "expected four orders without quads")
    sizes = {"MANIFEST": len(manifest)}
    rows = set()
    magics = set()
    for i, name in enumerate(FILES):
        file = path / name
        sizes[name] = file.stat().st_size
        with file.open("rb") as source:
            head = source.read(24)
            source.seek(-32, os.SEEK_END)
            require(source.read(32) == manifest[10+i*32:42+i*32], "unbound file " + name)
            if i:
                magics.add(head[:8].decode("ascii"))
                rows.add(int.from_bytes(head[8:16], "little"))
                require(head[16:] == (256).to_bytes(8, "little"), "incorrect page size")
    require(len(rows) == len(magics) == 1, "mixed index geometry")
    return dict(files_bytes=sizes, manifest_sha256=digest(manifest), rows=rows.pop(),
                codec=magics.pop())


def require_snapshot(state, graph):
    if graph == WD:
        require(state == dict(files_bytes=WD_FILES, manifest_sha256=WD_MANIFEST,
                              rows=WD_ROWS, codec="RDFIDX05"), "unexpected WDBench snapshot")
    else:
        require(graph in CONTROLS and state["codec"] == "RDFIDX0" + graph[-1],
                "wrong control snapshot")


def host():
    system = platform.system()
    if system == "Linux":
        boot = Path("/proc/sys/kernel/random/boot_id").read_bytes()
    else:
        require(system == "Darwin", "Linux or Darwin required")
        boot = subprocess.check_output(["sysctl", "-n", "kern.bootsessionuuid"])
    return dict(system=system, boot_sha256=digest(boot.strip()), machine=platform.machine(),
                kernel=platform.release())


def measure(binary, snapshot, graph, system):
    env = {"LC_ALL": "C", "PATH": os.defpath}
    if graph.endswith("-v6"):
        env["TL_ADAPTIVE"] = "all"
    start = time.monotonic_ns()
    with subprocess.Popen([binary, snapshot, str(BUDGET >> 20)], env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
        raw = child.stdout.read()
        _, status, usage = os.wait4(child.pid, 0)
        child.returncode = os.waitstatus_to_exitcode(status)
    scale = 1024 if system == "Linux" else 1
    return dict(raw=raw.decode("utf-8", "replace"), exit_code=child.returncode,
                wall_ns=time.monotonic_ns() - start, user_s=usage.ru_utime,
                sys_s=usage.ru_stime, peak_rss_bytes=scale * usage.ru_maxrss,
                block_in=usage.ru_inblock, block_out=usage.ru_oublock,
                swaps=usage.ru_nswap, major_faults=usage.ru_majflt,
                adaptive=env.get("TL_ADAPTIVE"))


def run(release, snapshot, output, graph):
    snapshot, release = snapshot.resolve(strict=True), release.resolve(strict=True)
    require(not output.resolve().is_relative_to(snapshot), "receipt inside snapshot")
    binary = release / "pos_audit"
    record = dict(version=VERSION, graph=graph, host=host())
    with output.open("x", encoding="utf-8") as stream:
        try:
            record["revision"] = (release / "revision").read_text().strip()
            require(record["revision"] == REVISION, "wrong executable source")
            record["binary_sha256"] = digest(binary.read_bytes())
            record["snapshot"] = inventory(snapshot)
            require_snapshot(record["snapshot"], graph)
            before = [(snapshot / k).stat() for k in WD_FILES]
            record["run"] = measure(binary, snapshot, graph, record["host"]["system"])
            after = [(snapshot / k).stat() for k in WD_FILES]
            for a, b in zip(before, after):
                require(os.path.samestat(a, b) and a.st_ctime_ns == b.st_ctime_ns
                        and a.st_mtime_ns == b.st_mtime_ns, "snapshot changed")
            require(inventory(snapshot) == record["snapshot"], "changed snapshot inventory")
            record["stable"] = True
            return verify(record)
        except Exception as err:
            record["failure"] = type(err).__name__
            raise
        finally:
            stream.write(json.dumps(record, sort_keys=True, indent=2) + "\n")


def verify(record):
    require("failure" not in record and record["stable"] is True, "audit failed")
    require(record["version"] == VERSION and record["revision"] == REVISION,
            "wrong audit revision")
    graph, snapshot, run = record["graph"], record["snapshot"], record["run"]
    require_snapshot(snapshot, graph)
    require(run["exit_code"] == 0 and run["peak_rss_bytes"] > 0 and run["wall_ns"] > 0
            and run["adaptive"] == ("all" if graph.endswith("-v6") else None),
            "incomplete audit")
    checked = parse(run["raw"], snapshot)
    if graph == WD:
        require(checked["capacity"]["predicates"] == WD_PREDICATES, "wrong predicate count")
    return checked


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    task = sub.add_parser("run")
    task.add_argument("release", type=Path)
    task.add_argument("snapshot", type=Path)
    task.add_argument("output", type=Path)
    task.add_argument("--control", choices=CONTROLS)
    sub.add_parser("verify").add_argument("receipt", type=Path)
    args = parser.parse_args()
    if args.command == "run":
        result = run(args.release, args.snapshot, args.output, args.control or WD)
    else:
        result = verify(json.loads(args.receipt.read_text()))
    print(json.dumps(result, sort_keys=True, indent=2))
