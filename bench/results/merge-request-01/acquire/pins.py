"""Offline pin checks and acquisition-time enrollment for a serial Mac trial."""

import os
from pathlib import Path
import platform
import re
import struct
import subprocess
import sys

import geometry
import protocol as p

ROLES = {"stock": "stock431", "candidate": "sipcli426"}
PROGRAM = {"ids": "wdbench-ids", "owned": "wdbench-owned", "http": "triplelight"}
SOURCE = ["Cargo.lock", "bench/vldb/wdbench/Cargo.lock", "src/bin/triplelight.rs",
          "src/bin/server.rs", "bench/vldb/wdbench/src/main.rs",
          "bench/vldb/wdbench/src/bin/wdbench-owned.rs", "crates/triplelight-exec/src/lib.rs",
          "crates/triplelight-exec/src/bgp/mod.rs",
          "crates/triplelight-storage/src/disk_index/reader/subjects.rs"]
BASE = "e2bd37c96d01721388d3878f0d349fba43295bdf"
BASE_TREE = "6ba4520e290aed681c2b696625ed3139e69e8577"
BUDGET = 1800


def members(path):
    entries = {}
    for line in path.read_text(encoding="utf-8").splitlines():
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


def enrollment(root, role, expected):
    build = root / ROLES[role]
    source = root / (ROLES[role]+"-src")
    if role == "stock":
        p.check((build/"tree").read_text().strip() == BASE_TREE, "stock is not #795")
    manifest = build / "SHA256SUMS"
    p.check(p.file_hash(manifest) == expected, "wrong build commitment")
    records = members(manifest)
    verified = {}
    for rel, digest in records.items():
        file = (build / rel).resolve(strict=True)
        p.check((file.is_relative_to(build) or file.is_relative_to(source)) and file not in verified,
                "build receipt location")
        before = stamp(file)
        p.check(p.file_hash(file) == digest and stamp(file) == before, "build file changed")
        verified[file] = digest
        if file.suffix == ".rc":
            p.check(file.read_bytes().strip() == b"0", "failed release stage")
    executables = {}
    for mode, name in PROGRAM.items():
        path = build/"target/release"/name
        p.check(path in verified and os.access(path, os.X_OK), "missing registered "+name)
        executables[mode] = dict(path=str(path), sha=verified[path], stamp=stamp(path))
    scan = "crates/triplelight-exec/src/bgp/scan"
    specific = ([scan + ".rs"] if role == "stock" else
                [scan + "/mod.rs", "bench/vldb/wdbench/src/merge_sip.rs"])
    sources = {name: p.file_hash(source/name) for name in SOURCE + specific}
    if role == "candidate":
        for name, pin in members(p.HERE/"source.sha256").items():
            p.check(p.file_hash(source / name) == pin, "driver/source drift")
            if name.endswith(("/worker.py", "/framed.py")):
                p.check(p.file_hash(p.HERE/"driver"/Path(name).name) == pin, "driver copy")
        observer = "crates/triplelight-exec/src/bgp/scan/merge_sip.rs"
        sources[observer] = p.file_hash(source/observer)
    return dict(pin=expected, entries=manifest.read_text(), executables=executables, sources=sources)


def host():
    p.check(sys.platform == "darwin", "macOS host required")
    def value(name):
        return subprocess.check_output(["/usr/sbin/sysctl", "-n", name], env=p.BASE_ENV)
    return dict(os=platform.release(), arch=platform.machine(), boot=p.sha(value("kern.bootsessionuuid")),
                memory=int(value("hw.memsize")), cpus=os.cpu_count(), python=sys.version,
                interpreter=p.file_hash(Path(sys.executable)))


def plan(root, scratch, kit, commits):
    seal(kit)
    base = scratch/"sip203/base"
    return dict(version="bi11-merge-sip-1", kit=kit, baseline=BASE, base_tree=BASE_TREE,
                root=str(root), scratch=str(scratch), base=str(base), snapshot=snapshot(base),
                limits=p.LIMITS, session_s=BUDGET, env=p.BASE_ENV, host=host(), builds={
                    role: enrollment(scratch, role, pin) for role, pin in commits.items()},
                queries=p.references(), predicted=geometry.verify(), jobs=p.schedule())


def verify(reg):
    seal(reg["kit"])
    p.check(reg["version"] == "bi11-merge-sip-1" and reg["baseline"] == BASE
            and reg["base_tree"] == BASE_TREE and reg["limits"] == p.LIMITS
            and reg["env"] == p.BASE_ENV and reg["session_s"] == BUDGET
            and reg["queries"] == p.references() and reg["predicted"] == geometry.verify()
            and reg["jobs"] == p.schedule(),
            "registration drift")
    p.check(reg["snapshot"] == p.decode((p.HERE/"base.json").read_bytes()), "different store identity")
    p.check(set(reg["builds"]) == set(ROLES), "build pair")
    for role, label in ROLES.items():
        info = reg["builds"][role]
        p.check(p.sha(info["entries"].encode()) == info["pin"], "release manifest drift")
        for mode, file in PROGRAM.items():
            row = info["executables"][mode]
            relative = "target/release/"+file
            path = Path(reg["scratch"])/label/relative
            pins = [line.split("  ", 1)[0] for line in info["entries"].splitlines()
                    if line.split("  ", 1)[-1].endswith(relative)]
            p.check(row["path"] == str(path) and pins == [row["sha"]], "binary pin")
        if role == "candidate":
            for rel, h in members(p.HERE/"source.sha256").items():
                if rel.endswith(("/worker.py", "/framed.py")):
                    p.check(p.file_hash(p.HERE/"driver"/Path(rel).name) == h, "driver source pin")
    for mode in p.MODES:
        p.check(reg["builds"]["candidate"]["executables"][mode]["sha"] !=
                reg["builds"]["stock"]["executables"][mode]["sha"], "identical stock and patch")


def recheck(root, reg):
    verify(reg)
    old = {role: data["pin"] for role, data in reg["builds"].items()}
    p.check(reg == plan(root, Path(reg["scratch"]), reg["kit"], old), "machine, build or input drift")


def program(reg, job):
    role = "stock" if job["arm"] == "S" else "candidate"
    return reg["builds"][role]["executables"][job["mode"]]
