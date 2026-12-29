"""Immutable assignments. Only plan() and recheck() need the original Mac, snapshot and binaries."""

import os
from pathlib import Path
import platform
import re
import struct
import subprocess
import sys

import protocol as p

PROGRAM = {"ids": "wdbench-ids", "owned": "wdbench-owned", "http": "triplelight"}
BUDGET = 1800
DISK = dict(min_free=2 << 30, session_bytes=256 << 20, file_bytes=4 << 20)
VERSION = "bi11-replication-v1"
AB_BUILD = "f4a93d7ccb52a2aeb014600ceb7c51bcbf72608384596129c80de3ad7e50f3b2"
BASE_PIN = "65205fe1c801f0db78d88b790d86a4dda52797594b51de6ca11baaddfa5fc32e"


def seal(pin):
    """Validate every file in the kit's fixed module/data directories."""
    manifest = p.HERE/"SHA256SUMS"
    p.check(p.file_hash(manifest) == pin, "kit digest")
    names = []
    for sub in ("", "queries", "jena", "driver"):
        folder = p.HERE/sub
        p.check(folder.resolve() == folder, "symlink in kit")
        for f in folder.iterdir():
            if f == manifest or f.is_dir():
                continue
            p.check(f.is_file() and not f.is_symlink(), "unexpected member")
            names.append(f.relative_to(p.HERE).as_posix())
    body = "".join(f"{p.file_hash(p.HERE/name)}  {name}\n" for name in sorted(names))
    p.check(body.encode() == manifest.read_bytes() and p.file_hash(p.HERE/"base.json") == BASE_PIN,
            "kit inventory mismatch")


def stamp(path):
    st = path.stat()
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]


def snapshot(base):
    return check_snapshot(base, p.decode((p.HERE/"base.json").read_bytes()))


def check_snapshot(base, old):
    p.check("stamps" in old, "enroll a full reference image first")
    p.check(base.is_dir() and {k.name for k in base.iterdir()} == set(old["stamps"]), "wrong snapshot")
    for rel, historical in old["stamps"].items():
        path = base / rel
        p.check(not path.is_symlink() and stamp(path) == historical, "snapshot identity: "+rel)
    p.check(p.file_hash(base/"MANIFEST") == old["manifest"], "manifest drift")
    # Full content verification at enrollment. Recheck identity and sampled PSO directory here.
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


def expected_hashes(info):
    """Check the enrolled manifest itself and bind all executable paths unambiguously."""
    manifest, release = Path(info["manifest"]), Path(info["release"])
    raw = info["entries"]
    p.check(manifest.is_absolute() and release.is_absolute() and
            p.sha(raw.encode()) == info["pin"], "build manifest pin")
    names = {}
    for line in raw.splitlines():
        h, key = line.split("  ", 1)
        p.check(re.fullmatch("[0-9a-f]{64}", h) and key and key not in names, "build line")
        names[key] = h
    for rc in ("workers.rc", "server.rc"):
        if rc in names:
            p.check(names[rc] == p.sha(b"0\n"), "build reported a failure")
    expected = {}
    for mode, binary in PROGRAM.items():
        hits = [h for key, h in names.items() if manifest.parent / key == release / binary]
        p.check(len(hits) == 1, "missing/duplicate executable in manifest: "+binary)
        expected[mode] = hits[0]
    return expected


def enrollment(spec):
    manifest = Path(spec["manifest"])
    p.check(manifest.resolve() == manifest and manifest.stat().st_size <= 1 << 20, "build receipt")
    info = dict(spec, entries=manifest.read_bytes().decode(), executables={})
    for mode, digest in expected_hashes(info).items():
        path = Path(spec["release"]) / PROGRAM[mode]
        before = stamp(path)
        p.check(path.resolve() == path and path.is_file() and os.access(path, os.X_OK)
                and p.file_hash(path) == digest and stamp(path) == before, "changed binary: "+mode)
        info["executables"][mode] = dict(path=str(path), stamp=before, sha=digest)
    return info


def host():
    p.check(sys.platform == "darwin", "macOS host required")
    def value(name):
        return subprocess.check_output(["/usr/sbin/sysctl", "-n", name], env=p.BASE_ENV)
    return dict(os=platform.release(), arch=platform.machine(), boot=p.sha(value("kern.bootsessionuuid")),
                memory=int(value("hw.memsize")), cpus=os.cpu_count(), python=sys.version,
                interpreter=p.file_hash(Path(sys.executable)))


def protocol(panel, blocks, stock):
    return dict(version=VERSION, panel=panel, blocks=blocks, limits=p.LIMITS, disk=DISK,
                env=p.BASE_ENV, session_s=BUDGET, jena_capture=p.JENA, queries=p.references(),
                policies=p.policies(panel, stock), jobs=p.schedule(panel, blocks, stock))


def plan(root, base, kit, panel, blocks, specs):
    seal(kit)
    p.check(root.resolve() == root and base.resolve() == base and not root.is_relative_to(base)
            and not root.is_relative_to(p.HERE), "output must be disjoint from kit and store")
    return dict(root=str(root), base=str(base), kit=kit, host=host(), snapshot=snapshot(base),
                builds={role: enrollment(spec) for role, spec in specs.items()},
                **protocol(panel, blocks, "stock" in specs))


def verify_contract(reg):
    seal(reg["kit"])
    builds = reg["builds"]
    p.check(set(builds) in ({"candidate"}, {"candidate", "stock"}), "build roster")
    p.check(reg["panel"] not in ("C", "D") or builds["candidate"]["pin"] != AB_BUILD,
            "the A/B build has no subject access control")
    expected = protocol(reg["panel"], reg["blocks"], "stock" in builds)
    p.check(p.wire({k: reg[k] for k in expected}) == p.wire(expected), "assignment drift")
    p.check(reg["snapshot"] == p.decode((p.HERE/"base.json").read_bytes()), "snapshot pin")
    p.check(Path(reg["root"]).is_absolute() and Path(reg["base"]).is_absolute() and
            re.fullmatch("[0-9a-f]{64}", reg["host"]["boot"]), "root or boot")
    for info in builds.values():
        p.check(set(info["executables"]) == set(PROGRAM), "binary roster")
        for mode, digest in expected_hashes(info).items():
            item = info["executables"][mode]
            p.check(item["path"] == str(Path(info["release"])/PROGRAM[mode])
                    and item["sha"] == digest and len(item["stamp"]) == 5, "binary identity")
    if "stock" in builds:
        for mode in PROGRAM:
            p.check(builds["stock"]["executables"][mode]["sha"] !=
                    builds["candidate"]["executables"][mode]["sha"], "identical stock and candidate")


def verify(reg):
    verify_contract(reg)
    from enrolled import admit
    admit(reg)


def recheck(root, reg):
    specs = {role: {k: data[k] for k in ("manifest", "release", "pin")}
             for role, data in reg["builds"].items()}
    now = plan(root, Path(reg["base"]), reg["kit"], reg["panel"], reg["blocks"], specs)
    p.check(p.wire(now) == p.wire(reg), "kit, machine, build or input drift")


def program(reg, job):
    role = "stock" if job["arm"] == "stock" else "candidate"
    return reg["builds"][role]["executables"][job["mode"]]
