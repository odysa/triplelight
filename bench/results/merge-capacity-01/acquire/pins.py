"""Offline pin checks and acquisition-time enrollment for a serial Mac trial."""

import os
from pathlib import Path
import platform
import re
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol as p

TREE = "c18545bd32a30713290de4ab548d7df7ead49fb6"
PARENT = "0a5720d8c44753f91b5b6a1c92e095958b735f847ba973d0792000a16a3bdb7f"
BUILD = "508902762bd7f66ff1eedc4787e12391b4fc3e2353a4e353431d0a2b17dbbc4b"
BINARY_SHA = "01da8b6ce1799d6e1a6ce5dd24872b3edc724618b62e6d128b58a33bcd724f01"
REPORT = "c35bf7edfeffc455abe069285f7830abe15ec3aec8fb4499551e796b5206da5e"
REGISTERED = "a25bbe7ca26aa2c82aad8f959e2f77fc3a2fd4120da670ce12f5ab1fa47314a1"
PREDICTIONS = {
    "cliff472": dict(manifest="2f8e5385fd093345cea6aa6c21f96ff326344b79303eae5fe2c8c2412c320cd4",
                     source="counts.tsv", table="b1de8c1e86a9f0bc674e4e86f8ad40559aac6b2bb4622a624d7d4861971853a4"),
    "featureforecast471": dict(manifest="95e01e90164d8dd57726100fdfd346143a523500d55b160a8ab080c66458c571",
                               source="predictions.tsv",
                               table="11c1dd95a1befa7cb25b823fde758f7268cd2bbc938d572db6dd7888e85ea2e6"),
}
VERSION = "bi11-sip-capacity-468-1"
BINARY = "target/release/wdbench-ids"
FILES = {"kit", "machine", "source", "source.after", "tree", "test.log", "test.rc",
         "build.log", "build.rc", BINARY}
BUDGET = 900
RESERVE = 120
RAW_LIMIT = 24 << 20
BUILD_DIR = "sipcross454-build01"
BANNED = ("TL_MERGE_SIP", "TL_PHYSICAL", "TRIPLELIGHT_TRACE_PLAN", p.CACHE, p.TRACE)


def in_session(elapsed, utc_elapsed, reserve=0):
    return max(elapsed, utc_elapsed) <= (BUDGET-reserve)*10**9


def clean(environment):
    p.check(not any(name in environment for name in BANNED), "ambient policy or instrumentation")


def commitments(items):
    p.check(isinstance(items, list) and len(items) <= 32
            and all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v) for v in items)
            and len(set(items)) == len(items), "invalid or duplicate external commitment")
    return items



def members(path):
    return parse(path.read_text(encoding="utf-8"))


def parse(text):
    entries = {}
    for line in text.splitlines():
        h, key = line.split("  ", 1)
        p.check(re.fullmatch("[0-9a-f]{64}", h) and key and key not in entries, "pin format")
        entries[key] = h
    return entries


def seal(pin):
    path = p.HERE / "SHA256SUMS"
    p.check(p.file_hash(path) == pin, "kit digest")
    hashes = members(path)
    for rel, h in hashes.items():
        entry = p.HERE / rel
        p.check(entry.resolve() == entry and entry.is_relative_to(p.HERE)
                and p.file_hash(entry) == h, "changed kit file")
    p.check(hashes.get("parent454.sha256") == PARENT and hashes.get("build454.sha256") == BUILD,
            "incorrect 454 predecessor")
    p.check(hashes["forecasts/registered.tsv"] == REGISTERED, "canonical forecast commitment")
    for name, meta in PREDICTIONS.items():
        key = f"forecasts/{name}.sha256"
        source = meta["source"]
        p.check(hashes[key] == meta["manifest"] and hashes["forecasts/"+source] ==
                members(p.HERE/key)[source] == meta["table"], "forecast commitment")
    old = members(p.HERE/"parent454.sha256")
    for key in ("queries/feature7.rq", "queries/types3.rq", "queries/types4.rq",
                "driver/worker.py", "driver/framed.py", "driver/LICENSE"):
        p.check(hashes.get(key) == old[key], "changed frozen input")
    actual = {str(x.relative_to(p.HERE)) for x in p.HERE.rglob("*")
              if x.is_file() and x != path and "__pycache__" not in x.parts}
    p.check(set(hashes) == actual, "unregistered kit content")
    for directory in (p.HERE, p.HERE/"driver"):
        for py in directory.glob("*.py"):
            p.check(str(py.relative_to(p.HERE)) in hashes, "unregistered module")


def stamp(path):
    st = path.stat()
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]


def snapshot(base):
    old = p.decode((p.HERE/"base.json").read_bytes())
    p.check(base.is_dir() and {k.name for k in base.iterdir()} == set(old["stamps"]), "wrong snapshot")
    for rel, historical in old["stamps"].items():
        path = base / rel
        p.check(not path.is_symlink() and stamp(path) == historical, "snapshot identity: "+rel)
    p.check(p.file_hash(base/"MANIFEST") == old["manifest"], "manifest drift")
    # Same 216 bytes as sipclock206. This is an identity check, not a graph rescan.
    n = p.LIMITS["expected_triples"]
    with (base/"pso").open("rb", buffering=0) as src:
        p.check(src.read(24) == struct.pack("<8sQQ", b"RDFIDX05", n, 256), "index version")
        start = old["stamps"]["pso"][2] - 32 - ((n+255)//256)*36
        witness = bytearray()
        for block in (210159, 210160, 210161, 211160, 213160, 213596, 213597, 213598):
            src.seek(start + block*36)
            witness.extend(src.read(24))
        p.check(p.sha(witness) == old["sample_sha256"], "PSO directory drift")
    return old


def enrollment(build):
    expected = BUILD
    manifest = build/"SHA256SUMS"
    p.check(p.file_hash(manifest) == expected and manifest.resolve() == manifest, "build commitment")
    records = members(manifest)
    p.check(set(records) == FILES, "release roster")
    for rel, digest in records.items():
        file = build/rel
        before = stamp(file)
        p.check(file.resolve() == file and p.file_hash(file) == digest and stamp(file) == before,
                "build changed: "+rel)
        if file.suffix == ".rc":
            p.check(file.read_bytes() == b"0\n", "failed build or tests")
    p.check((build/"kit").read_bytes() == (PARENT+"\n").encode()
            and (build/"tree").read_bytes() == (TREE+"\n").encode(), "release identity")
    p.check(records[BINARY] == BINARY_SHA and records["source"] == records["source.after"],
            "frozen release drift")
    path = build/BINARY
    p.check(os.access(path, os.X_OK), "worker executable")
    return dict(pin=expected, entries=manifest.read_text(), directory=str(build),
                program=dict(path=str(path), sha=records[BINARY], stamp=stamp(path)))


def host():
    p.check(sys.platform == "darwin", "macOS host required")
    def value(name):
        return subprocess.check_output(["/usr/sbin/sysctl", "-n", name], env=p.BASE_ENV)
    return dict(os=platform.release(), arch=platform.machine(), boot=p.sha(value("kern.bootsessionuuid")),
                memory=int(value("hw.memsize")), cpus=os.cpu_count(), python=sys.version,
                interpreter=p.file_hash(Path(sys.executable)))


def settings(kit, forecasts):
    return dict(version=VERSION, kit=kit, tree=TREE, parent=PARENT, prior_report=REPORT,
                predictions={k: v.copy() for k, v in PREDICTIONS.items()}, forecast_table=REGISTERED,
                forecasts=commitments(forecasts), limits=p.LIMITS.copy(), capacities=list(p.CAPACITIES),
                session_s=BUDGET, reserve_s=RESERVE, raw_limit=RAW_LIMIT, timing_hypotheses=p.HYPOTHESES.copy(),
                env=p.BASE_ENV.copy(), queries=p.references(), jobs=p.schedule())


def plan(root, build, kit, forecasts):
    clean(os.environ)
    seal(kit)
    scratch = p.HERE.parents[1]
    p.check(build == scratch/BUILD_DIR and root.parent == scratch and
            root.name.startswith("capacity468-"), "private output paths")
    base = scratch/"sip203/base"
    return dict(**settings(kit, forecasts), root=str(root), base=str(base),
                snapshot=snapshot(base), host=host(), build=enrollment(build))


def hex_digest(v):
    return isinstance(v, str) and bool(re.fullmatch("[0-9a-f]{64}", v))


def verify(reg):
    kit = reg["kit"]
    seal(kit)
    expected = settings(kit, reg["forecasts"])
    p.check(set(reg) == set(expected) | {"root", "base", "snapshot", "host", "build"} and
            p.wire({k: reg[k] for k in expected}) == p.wire(expected), "registration drift")
    p.check(p.wire(reg["snapshot"]) == p.wire(p.decode((p.HERE/"base.json").read_bytes())), "store identity")
    host = reg["host"]
    p.check(hex_digest(host["boot"]) and hex_digest(host["interpreter"])
            and all(type(host[k]) is int and host[k] > 0 for k in ("memory", "cpus"))
            and all(isinstance(host[k], str) and host[k] for k in ("os", "arch", "python")), "host identity")
    info = reg["build"]
    p.check(p.sha(info["entries"].encode()) == info["pin"] == BUILD, "release manifest drift")
    hashes = parse(info["entries"])
    p.check(set(hashes) == FILES and hashes["test.rc"] == hashes["build.rc"] == p.sha(b"0\n")
            and hashes["source"] == hashes["source.after"]
            and hashes["tree"] == p.sha((TREE+"\n").encode())
            and hashes["kit"] == p.sha((PARENT+"\n").encode()), "build proof")
    root, build = Path(reg["root"]), Path(info["directory"])
    stat = info["program"]["stamp"]
    p.check(root.is_absolute() and root.name.startswith("capacity468-") and
            build == root.parent/BUILD_DIR and reg["base"] == str(root.parent/"sip203/base") and
            info["program"]["path"] == str(build/BINARY)
            and hashes[BINARY] == info["program"]["sha"] == BINARY_SHA
            and isinstance(stat, list) and len(stat) == 5 and all(type(n) is int for n in stat),
            "binary pin")


def recheck(root, reg):
    verify(reg)
    current = plan(root, Path(reg["build"]["directory"]), reg["kit"], reg["forecasts"])
    p.check(p.wire(reg) == p.wire(current), "machine, build or input drift")


def program(reg, job):
    p.check(job["mode"] == "ids", "unexpected interface")
    return reg["build"]["program"]
