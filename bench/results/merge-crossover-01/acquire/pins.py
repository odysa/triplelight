"""Offline pin checks and acquisition-time enrollment for a serial Mac trial."""

import os
from pathlib import Path
import platform
import re
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import geometry
import protocol as p

TREE = "c18545bd32a30713290de4ab548d7df7ead49fb6"
ORIGINAL = "be5a56c38bc0bb6acbfabb5bfa2f1596d6ce773ba45a1122582382a32b8b0b1b"
REPORT = "5a3c3e2317ba5a4b929a8726dbf881aa870090b2e1ac47da5bf40cde6af7c7f3"
VERSION = "bi11-sip-cross-454-1"
BINARY = "target/release/wdbench-ids"
FILES = {"kit", "machine", "source", "source.after", "tree", "test.log", "test.rc",
         "build.log", "build.rc", BINARY}
BUDGET = 900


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


def source(kit):
    """Owner runs on the original host before and after private compilation."""
    seal(kit)
    root = p.HERE.parents[1]
    src, prior = root/"sipcli426-src", root/"sipcli426"
    p.check(p.file_hash(prior/"SHA256SUMS") == ORIGINAL
            and (prior/"tree").read_bytes() == (TREE+"\n").encode(), "prior build identity")
    p.check(p.file_hash(prior/"tree") == members(prior/"SHA256SUMS")["tree"], "prior tree pin")
    for rel, digest in members(p.HERE/"source.sha256").items():
        p.check(p.file_hash(src/rel) == digest, "source changed: "+rel)
        if rel.endswith(("/worker.py", "/framed.py")):
            p.check(p.file_hash(p.HERE/"driver"/Path(rel).name) == digest, "transport pin")
    files = {rel: p.file_hash(src/rel) for rel in ("Cargo.lock", "Cargo.toml")}
    for dir_ in ("crates", "src"):
        for file in sorted((src/dir_).rglob("*")):
            if file.is_file() and "target" not in file.parts and file.suffix in (".rs", ".toml", ".lock"):
                p.check(file.resolve() == file, "source symlink")
                files[str(file.relative_to(src))] = p.file_hash(file)
    return dict(kit=kit, prior=ORIGINAL, tree=TREE, source=files)


def enrollment(build, kit, expected):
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
    p.check((build/"kit").read_bytes() == (kit+"\n").encode()
            and (build/"tree").read_bytes() == (TREE+"\n").encode(), "release identity")
    p.check(records["source"] == records["source.after"] == p.sha(p.wire(source(kit))),
            "external source drift")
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


def plan(root, build, kit, commit, cache=256):
    seal(kit)
    scratch = p.HERE.parents[1]
    p.check(build.parent == root.parent == scratch and root != build
            and root.name.startswith("sipcross454-") and build.name.startswith("sipcross454-"),
            "private output paths")
    base = scratch/"sip203/base"
    return dict(version=VERSION, kit=kit, tree=TREE, prior_report=REPORT, root=str(root),
                base=str(base), snapshot=snapshot(base), limits=dict(p.LIMITS, cache_mb=cache),
                study=p.study(cache), session_s=BUDGET,
                env=p.BASE_ENV, host=host(), build=enrollment(build, kit, commit),
                queries=p.references(), predicted=geometry.verify(), jobs=p.schedule(cache))


def verify(reg):
    kit = reg["kit"]
    seal(kit)
    cache = reg["limits"]["cache_mb"]
    p.check(reg["version"] == VERSION and reg["tree"] == TREE and reg["prior_report"] == REPORT
            and reg["study"] == p.study(cache) and p.wire(reg["limits"]) == p.wire(dict(p.LIMITS, cache_mb=cache))
            and reg["env"] == p.BASE_ENV and reg["session_s"] == BUDGET
            and reg["queries"] == p.references() and reg["predicted"] == geometry.verify()
            and p.wire(reg["jobs"]) == p.wire(p.schedule(cache)), "registration drift")
    p.check(reg["snapshot"] == p.decode((p.HERE/"base.json").read_bytes()), "store identity")
    info = reg["build"]
    p.check(p.sha(info["entries"].encode()) == info["pin"], "release manifest drift")
    hashes = parse(info["entries"])
    p.check(set(hashes) == FILES and hashes["test.rc"] == hashes["build.rc"] == p.sha(b"0\n")
            and hashes["source"] == hashes["source.after"]
            and hashes["tree"] == p.sha((TREE+"\n").encode())
            and hashes["kit"] == p.sha((kit+"\n").encode()), "build proof")
    build = Path(info["directory"])
    p.check(build.parent == Path(reg["root"]).parent and
            reg["base"] == str(build.parent/"sip203/base") and
            info["program"]["path"] == str(build/BINARY)
            and hashes[BINARY] == info["program"]["sha"], "binary pin")


def recheck(root, reg):
    verify(reg)
    build = reg["build"]
    p.check(reg == plan(root, Path(build["directory"]), reg["kit"], build["pin"], reg["limits"]["cache_mb"]),
            "machine, build or input drift")


def program(reg, job):
    p.check(job["mode"] == "ids", "unexpected interface")
    return reg["build"]["program"]


if __name__ == "__main__":
    sys.stdout.buffer.write(p.wire(source(sys.argv[1])))
