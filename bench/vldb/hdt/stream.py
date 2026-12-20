#!/usr/bin/env python3
"""Compare two trusted HDT adapter revisions on one boot. See the adapter README."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
from storage import boot_id, measure, sha256, store_files

ORDER = "ABBAABBA"
ROWS = 1_572_864


def revision(ref):
    return subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", ref + "^{commit}"],
        cwd=ROOT, text=True,
    ).strip()


def build(rev, work):
    work.mkdir()
    source = work / "source"
    source.mkdir()
    # Reproduce two committed trees without editing the current checkout.
    with tempfile.TemporaryFile() as archive:
        paths = ["Cargo.toml", "Cargo.lock", "rust-toolchain.toml", "crates",
                 "examples", "tests", "src", "vendor", "bench/vldb/hdt"]
        subprocess.run(["git", "archive", rev, *paths], cwd=ROOT, stdout=archive, check=True)
        archive.seek(0)
        subprocess.run(["tar", "-xf", "-"], cwd=source, stdin=archive, check=True)
    adapter = source / "bench/vldb/hdt"

    def compile_one(command, dest, *flags):
        command = ["cargo", command, "--release", "--locked", "--message-format=json", *flags]
        result = subprocess.check_output(command, cwd=adapter, text=True)
        [exe] = [r["executable"] for r in map(json.loads, result.splitlines()) if r.get("executable")]
        shutil.copy2(exe, work / dest)

    compile_one("build", "import")
    # The scan needs the private edges() function. Compile the same test-only
    # module against each revision, independently of each unmodified CLI.
    shutil.copyfile(HERE / "stream.rs", adapter / "src/control.rs")
    with (adapter / "src/main.rs").open("a") as source_file:
        source_file.write("\n#[cfg(test)] mod control;\n")
    compile_one("test", "reader", "--no-run")
    tests = subprocess.check_output([work / "reader", "--list"], text=True).splitlines()
    for case in ("lists", "graph", "scan"):
        if f"control::{case}: test" not in tests:
            raise RuntimeError(f"missing control {case}")
    subprocess.run([work / "reader", "--skip", "control::", "--test-threads=2"], check=True)


def write_nt(path):
    def iri(role, i):
        return f"<urn:{role}{i:06}>"

    def obj(i):
        if i < 256:
            return iri("b", i)
        if i < 32768:
            return f'"value-α-{i:06}"@en'
        return iri("o", i)

    objects = [obj(i) for i in range(65536)]
    predicates = [iri("p", i) for i in range(8192)]
    count = 0
    with path.open("x", encoding="utf-8", newline="\n") as out:
        for s in range(131072):
            subject = iri("b" if s < 256 else "s", s)
            for p in range(8):
                group = s * 8 + p
                start = group % 65536
                for o in range(start, start + 1 + (p % 2 == 0)):
                    out.write(f"{subject} {predicates[group % 8192]} {objects[o]} .\n")
                    count += 1
    if count != ROWS:
        raise RuntimeError("unexpected oracle size")


def identity(path):
    return {"bytes": path.stat().st_size, "sha256": sha256(path)}


def run(args, work):
    revs = {k: revision(rev) for k, rev in zip("AB", (args.baseline, args.candidate))}
    for label, rev in revs.items():
        build(rev, work / label)

    def hashes():
        return {k: {app: sha256(work / k / app) for app in ("reader", "import")} for k in "AB"}

    binaries = hashes()
    if any(binaries["A"][app] == binaries["B"][app] for app in binaries["A"]):
        raise RuntimeError("identical binaries")
    boot = boot_id()
    oracle = args.oracle.resolve()
    result = dict(revisions=revs, binary_sha256=binaries, oracle_sha256=sha256(oracle),
                  order=ORDER, boot_sha256=hashlib.sha256(boot.encode()).hexdigest(),
                  system=platform.system(), machine=platform.machine(), kernel=platform.release(),
                  cpus=os.cpu_count(), rayon_threads=int(os.environ["RAYON_NUM_THREADS"]),
                  harness_sha256={name: sha256(HERE / name) for name in ("stream.rs", "stream.py")},
                  scans={}, graph={})

    def control(arm, case):
        return [work / arm / "reader", "--exact", "control::" + case, "--test-threads=1"]

    for repeat in (1, 8):
        source = work / f"edges-{repeat}"
        os.environ.update(TL_CONTROL_INPUT=str(source), TL_CONTROL_REPEAT=str(repeat))
        subprocess.run(control("A", "lists"), check=True)
        before = identity(source)
        samples = [measure(k, control(k, "scan")) for k in ORDER]
        if identity(source) != before:
            raise RuntimeError("changed adjacency data")
        result["scans"][repeat] = dict(source=before, rows=1 << 24, samples=samples)
        print(f"verified {len(samples)} scans with {repeat} objects per group", flush=True)

    hdt, nt = work / "control.hdt", work / "oracle.nt"
    os.environ["TL_CONTROL_INPUT"] = str(hdt)
    subprocess.run(control("A", "graph"), check=True)
    write_nt(nt)
    graph = result["graph"]
    graph.update(hdt=identity(hdt), nt=identity(nt), rows=ROWS, samples=[], rejections={})
    expected = work / "expected"
    measure("oracle", [oracle, "build-disk", nt, expected, "--orders=4",
                       "--build-external", "--parallel-load=2"])
    files = graph["files"] = store_files(expected, 4)
    scratch = work / "scratch"
    scratch.mkdir()

    def verify(k, base):
        if store_files(base, 4) != files:
            raise RuntimeError("different store files")
        sample = measure(k, [oracle, "verify", base, "--cache-mb=128", f"--scratch={scratch}"])
        if any(scratch.iterdir()) or store_files(base, 4) != files:
            raise RuntimeError("verification side effects")
        return sample

    verify("oracle", expected)
    for i, k in enumerate(ORDER):
        dest = work / f"build-{i}"
        row = measure(k, [work / k / "import", hdt, dest, "1", str(ROWS)])
        graph["samples"].append(dict(build=row, verify=verify(k, dest)))
        shutil.rmtree(dest)
    data = bytearray(hdt.read_bytes())
    data[-1] ^= 1
    for fault, payload in [("crc", data), ("truncated", data[:-1]),
                           ("trailing", hdt.read_bytes() + b"\0"), ("count", hdt.read_bytes())]:
        copy = work / fault
        copy.write_bytes(payload)
        for k in "AB":
            dest = work / (fault + k)
            p = subprocess.run([work / k / "import", copy, dest, "1", str(ROWS + (fault == "count"))],
                               capture_output=True)
            if p.returncode != 1 or b"panic" in p.stderr or (dest / "MANIFEST").exists():
                raise RuntimeError(f"unexpected {fault} result for {k}")
            graph["rejections"][fault + k] = p.returncode
    if identity(hdt) != graph["hdt"] or identity(nt) != graph["nt"]:
        raise RuntimeError("changed graph input")
    if hashes() != binaries or sha256(oracle) != result["oracle_sha256"] or boot_id() != boot:
        raise RuntimeError("binary or boot changed")
    print(f"verified {len(ORDER)} complete imports against N-Triples", flush=True)
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("baseline")
    cli.add_argument("candidate")
    cli.add_argument("oracle", type=Path, help="triplelight binary with verify --scratch")
    cli.add_argument("output", type=Path, help="new JSON file")
    args = cli.parse_args()
    if args.output.exists() or args.output.is_symlink():
        cli.error("output already exists")
    if "RAYON_NUM_THREADS" not in os.environ or int(os.environ["RAYON_NUM_THREADS"]) < 1:
        cli.error("set RAYON_NUM_THREADS to a positive count")
    with tempfile.TemporaryDirectory(dir=args.output.resolve().parent) as tmp:
        work = Path(tmp).resolve()
        os.environ["CARGO_TARGET_DIR"] = str(Path(os.getenv("CARGO_TARGET_DIR", work / "target")).resolve())
        report = run(args, work)
    with args.output.open("x") as out:
        json.dump(report, out, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
