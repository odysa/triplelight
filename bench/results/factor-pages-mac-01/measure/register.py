"""Commit to immutable kit, builds, inputs, schedule, policies, and OS boot."""
from pathlib import Path
import os
import platform
import re
import struct
import subprocess
import sys

import protocol as p

DISK = dict(min_free=1 << 30, session_bytes=512 << 20, file_bytes=4 << 20)


def boot():
    if sys.platform == "darwin":
        token = subprocess.check_output(["/usr/sbin/sysctl", "-n", "kern.bootsessionuuid"], env=p.BASE_ENV)
    elif sys.platform == "linux":
        token = Path("/proc/sys/kernel/random/boot_id").read_bytes()
    else:
        raise ValueError("requires wait4 and boot identity")
    return p.digest(token)


def host():
    return dict(system=sys.platform, kernel=platform.release(), arch=platform.machine(),
                boot=boot(), cpus=os.cpu_count(), python=sys.version, interp=p.sha(Path(sys.executable)))


def stamp(path):
    st = path.stat()
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]


def identify(path):
    before = stamp(path)
    p.need(path.is_file() and path.resolve() == path, "irregular input "+str(path))
    h = p.sha(path)
    p.need(stamp(path) == before, "input drift "+str(path))
    return dict(path=str(path), stamp=before, sha=h)


def store_id(root, n):
    p.need(root.is_dir() and root.resolve() == root, "snapshot path")
    files = sorted(root.iterdir())
    p.need({"MANIFEST", "dictionary.unified", "spo", "pso", "pos", "osp"} <= {f.name for f in files},
           "missing graph files")
    with (root/"pso").open("rb") as f:
        p.need(f.read(24) == struct.pack("<8sQQ", b"RDFIDX05", n, 256), "wrong PSO size or version")
    return {f.name: identify(f) for f in files}


def build(root, pin, modes):
    path = root/"SHA256SUMS"
    p.need(path.stat().st_size <= 1 << 20 and p.sha(path) == pin, "build pin")
    members = {}
    for line in path.read_text().splitlines():
        h, name = line.split("  ", 1)
        p.need(name and name not in members and re.fullmatch("[0-9a-f]{64}", h), "receipt entry")
        members[name] = h
    for rc in ("workers.rc", "server.rc"):
        p.need(members.get(rc) == p.digest(b"0\n"), "build exit")
    programs = {}
    for mode in modes:
        exe = root/"target/release"/p.PROGRAMS[mode]
        item = identify(exe)
        p.need(os.access(exe, os.X_OK) and [h for name, h in members.items() if root/name == exe]
               == [item["sha"]], "executable drift")
        programs[mode] = item
    return dict(root=str(root), pin=pin, members=members, executables=programs)


def files(reg):
    q = Path(reg["fixture"])
    paths = [q/"data.nt", q/"queries.json"]
    if (q/"spec.json").is_file():
        paths.append(q/"spec.json")
    return {f.name: identify(f) for f in paths}


def verify(reg):
    p.proof(reg["kit"])
    p.need(reg["version"] == p.V and reg["disk"] == DISK and reg["env"] == p.BASE_ENV, "protocol")
    lim = reg["limits"]
    p.need(lim == p.params(lim["expected_triples"], lim["timeout"], lim["memory_mb"]), "request limits")
    p.need(1 <= reg["seconds"] <= 14400 and 1 <= reg["calls"] <= 30, "session limits")
    modes = reg["modes"]
    p.need(set(reg["builds"]) == {"stock", "candidate"} and
           all(set(b["executables"]) == set(modes) for b in reg["builds"].values()), "build roster")
    for mode in modes:
        p.need(len({v["executables"][mode]["sha"] for v in reg["builds"].values()}) == 2, "same build")
    cases = p.roster(list(reg["cases"].values()), reg["scope"], reg["subset"])
    p.need(cases == reg["cases"] and reg["jobs"] == p.schedule(cases, modes, reg["blocks"]), "jobs")


def recheck(root, reg):
    verify(reg)
    p.need(str(root) == reg["root"] and reg["host"] == host(), "host, root or boot drift")
    p.need(reg["inputs"] == files(reg), "fixture drift")
    p.need(reg["snapshot"] == store_id(Path(reg["store"]), reg["limits"]["expected_triples"]), "store drift")
    for info in reg["builds"].values():
        p.need(info == build(Path(info["root"]), info["pin"], reg["modes"]), "changed build")


def freeze(a):
    p.proof(a.kit)
    root = a.root.resolve()
    fixture, store = a.fixture.resolve(strict=True), a.store.resolve(strict=True)
    p.need(not any(root.is_relative_to(d) for d in (p.HERE, fixture, store)), "use disjoint output")
    source = fixture/"data.nt"
    with source.open("rb") as inp:
        count = sum(1 for line in inp if line.strip() and not line.lstrip().startswith(b"#"))
    queries = (fixture/"queries.json").read_bytes()
    p.need(p.digest(queries) == a.queries_pin, "query pin")
    cases = p.roster(p.parse(queries), a.scope, a.cases)
    p.checker(a.oracle, a.oracle_pin, cases)
    builds = {name: build(getattr(a, name).resolve(strict=True), getattr(a, name+"_pin"), a.modes)
              for name in ("stock", "candidate")}
    reg = dict(version=p.V, kit=a.kit, root=str(root), host=host(), disk=DISK, env=p.BASE_ENV,
               fixture=str(fixture), store=str(store), limits=p.params(count, a.timeout, a.memory),
               snapshot=store_id(store, count), builds=builds, oracle=a.oracle_pin, cases=cases,
               scope=a.scope, subset=a.cases, modes=a.modes, seconds=a.seconds, blocks=a.blocks,
               calls=a.calls, jobs=p.schedule(cases, a.modes, a.blocks), standalone=a.standalone)
    reg["inputs"] = files(reg)
    p.need(reg["inputs"]["queries.json"]["sha"] == a.queries_pin, "query drift")
    verify(reg)
    root.mkdir()
    print("plan_sha="+p.save(root/"plan.json", reg))
    print("triples", count, "cases", len(cases), "workers", len(reg["jobs"]), "diagnostics",
          sum(j["block"] < 0 for j in reg["jobs"]))
