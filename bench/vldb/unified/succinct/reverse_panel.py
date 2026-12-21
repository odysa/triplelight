"""Audit reverse access experiments, optionally rebuild and replay one panel."""

import argparse
import csv
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
import tempfile

from evidence import DUMPS, HERE, RESULTS, require

NATIVE = "a0a97a7ac4f015b44cf0211fc72bf8ec2d7877ba"
LIFT = "0a47a2abe4d57a216e6e5a6fcefb093befa17e47"
STUDIES = {
    "a4": "7d2fc03b618eddf3fc99f3002e6f12e334f0230d",
    "a7-auto": LIFT,
    "a7-all": LIFT,
    "a8-64": "00dba0d9a6d860ee14be9206b89efece55dca859",
}
DICTIONARIES = {
    "ontology": "536c4456577c3de223598a88dc244f60d66e5cfed1875ac1dea202816a10afe1",
    "citations": "18203730d3ecc548872a10aa40af161ba00a99251aab998066ea221ce9d59ece",
}


def inspect(path, probes):
    by_arm = defaultdict(list)
    with path.open() as stream:
        rows = list(csv.DictReader(line for line in stream if not line.startswith("#")))
    require(len(rows) == 13 * 35, path)
    seen = set()
    answers = {}
    for r in rows:
        strategy, group, rd = r["strategy"], r["group"], int(r["round"])
        count = group.startswith("count_")
        require(int(r["calls"]) == probes and 0 <= rd <= 12, path)
        ticket = (strategy, group, rd)
        require(ticket not in seen, ticket)
        seen.add(ticket)
        shape = (int(r["nonempty"]), int(r["matched"]))
        require(answers.setdefault(group, shape) == shape, (path, group, "divergence"))
        require(0 <= shape[0] <= probes and shape[0] <= shape[1], path)
        require(int(r["native_direct"]) + int(r["native_fallback"]) == (
            probes if strategy == "Native" and count else 0
        ), (path, ticket, "dispatch"))
        require((strategy == "Succinct") == bool(r["read_bytes"]), path)
        times = tuple(int(r[k]) for k in ("p50_ns", "p95_ns", "p99_ns", "max_ns", "ns"))
        require(times == tuple(sorted(times)), (path, ticket, "timings"))
        if rd:
            by_arm[strategy, group].append(r)
    require(len(answers) == 10 and answers["seek_hit"][0] == probes, path)
    for (strategy, group), records in by_arm.items():
        k = 4 if group.startswith("count_") else 3
        balance = Counter(int(r["slot"]) for r in records)
        require(balance == Counter({slot: 12 // k for slot in range(k)}), (path, group))
        require(len({r["read_bytes"] for r in records}) == 1, (strategy, group))
    return by_arm, answers


def summarize(directory, out):
    table = csv.writer(out, lineterminator="\n")
    table.writerow((
        "policy", "fixture", "group", "arm", "calls_per_round", "nonempty", "matched",
        "median_ns", "median_p50_ns", "median_p95_ns", "median_p99_ns", "read_bytes",
        "accepted_across_rounds", "fallback_across_rounds",
    ))
    for name in DUMPS:
        reference = None
        for policy in ("default", "packed"):
            by_arm, answers = inspect(directory / policy / f"{name}.csv", 512)
            if reference is None:
                reference = answers
            require(reference == answers, (name, policy, "answer mismatch"))
            for arm, group in sorted(by_arm):
                records = by_arm[arm, group]
                estimate = [median(int(r[key]) for r in records)
                            for key in ("ns", "p50_ns", "p95_ns", "p99_ns")]
                table.writerow((
                    policy, name, group, arm, 512, *answers[group], *estimate,
                    records[0]["read_bytes"],
                    sum(int(r["native_direct"]) for r in records),
                    sum(int(r["native_fallback"]) for r in records),
                ))
        if (directory / "smoke").exists():
            inspect(directory / "smoke" / f"{name}.csv", 32)


def archive(path, revision, files):
    path.mkdir()
    root = HERE.parents[3]
    data = subprocess.check_output(["git", "archive", revision, *files], cwd=root)
    subprocess.run(["tar", "-x", "-C", path], input=data, check=True)


def build(path, study):
    base = "bench/vldb/unified"
    native = path / "native"
    source = path / "source"
    archive(native, NATIVE, [
        "Cargo.toml", "Cargo.lock", "crates", "vendor", "src", f"{base}/production", f"{base}/contract.rs",
    ])
    archive(source, STUDIES[study], [f"{base}/succinct"])
    cargo = [
        "cargo", "+1.100.0", "build", "--release", "--lib", "--locked", "--jobs", "1",
        "--manifest-path", native / base / "production/Cargo.toml", "--target-dir", path / "build",
    ]
    subprocess.run(cargo, check=True)
    release = path / "build/release"
    dependencies = sorted({p.parent for p in release.rglob("*.rlib")})
    exe = path / "reverse-bench"
    compile_args = [
        "rustc", "+1.100.0", "--edition=2021", "-Dwarnings", "-O", "-Ccodegen-units=1",
        *[f"-Ldependency={p}" for p in dependencies],
        f"--extern=production={release}/libproduction.rlib", source / base / "succinct/reverse_bench.rs",
    ]
    subprocess.run([*compile_args, "--test", "-o", path / "tests"], check=True)
    subprocess.run([path / "tests", "--test-threads=1"], check=True, stdout=sys.stderr)
    subprocess.run([*compile_args, "-o", exe], check=True)
    return exe


def replay(output, data, study):
    output.mkdir(parents=True, exist_ok=False)
    for name, (_, expected) in DUMPS.items():
        case = data / f"l4-pilot-{name}"
        require(sha256((case / "rows.bin").read_bytes()).hexdigest() == expected, name)
        dictionary = case / "db/dictionary.unified"
        require(sha256(dictionary.read_bytes()).hexdigest() == DICTIONARIES[name], dictionary)
    with tempfile.TemporaryDirectory() as temp:
        exe = build(Path(temp), study)
        for name in DUMPS:
            case = data / f"l4-pilot-{name}"
            policies = ("default", "packed") if name == "ontology" else ("packed", "default")
            for policy in policies:
                path = output / policy
                path.mkdir(exist_ok=True)
                timing = "-l" if platform.system() == "Darwin" else "-v"
                env = {"RAYON_NUM_THREADS": "1", "TMPDIR": temp}
                if study == "a8-64":
                    env["TL_SUCCINCT_LEAVES"] = "64"
                if study.startswith("a7-"):
                    env["TL_SUCCINCT_LIFT"] = study.split("-")[1]
                if policy == "packed":
                    env.update(TL_PACKED_TAIL="full", TL_PACKED_LAYOUT="adaptive")
                with (path / f"{name}.csv").open("xb") as out, (path / f"{name}.time").open("xb") as err:
                    subprocess.run([
                        "/usr/bin/time", timing, "nice", "-n", "16", exe,
                        case / "rows.bin", case / "db", "512", "12",
                    ], env=env, stdout=out, stderr=err, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", choices=STUDIES, default="a4")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--data", type=Path)
    args = parser.parse_args()
    folder = RESULTS / "reverse" / args.study
    if args.output or args.data:
        if not (args.output and args.data):
            parser.error("replay needs both --data and --output")
        replay(args.output, args.data, args.study)
        folder = args.output
    summarize(folder, sys.stdout)
