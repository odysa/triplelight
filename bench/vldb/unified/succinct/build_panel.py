"""Replay source-pinned assembly ablations or audit the archived Latin panel."""
import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
from pathlib import Path
import platform
import re
from statistics import median
import subprocess
import sys
import tempfile

from evidence import (BANDS, DUMPS, RESULTS, SYNTHETIC, assemble, band_env, choices,
                      joint_env, read, require, stem)

FIXTURES = (*SYNTHETIC, *DUMPS)
ARMS = {
    "core": (0, "default"),
    "core_packed": (0, "packed"),
    "leaves": (64, "default"),
    "leaves_ranked": (64, "ranked"),
    "leaves_packed": (64, "packed"),
    "leaves_fused": (64, "fused"),
}
ASSEMBLY = {
    "core-optimal": "a18-core-optimal",
    "greedy": "a20-off",
    **{f"stable-{phase}": "a20-0" for phase in ("off", "plan", "emit", "both")},
}
COMPONENTS = ("image", "payload", "navigation", "framing", "replicas")
TIMES = ("build_ns", "write_ns", "open_ns")
FIELDS = ("fixture", "n", "round", "slot", "arm", *TIMES, *COMPONENTS, "sha256",
          "process_real_s", "process_user_s", "process_sys_s", "process_rss_bytes")


def timing():
    if platform.system() == "Darwin":
        return ["-l"]
    return ["-f", "%e real %U user %S sys\n%M maximum resident set size"]


def process(text):
    pattern = r"(\S+)\s+real\s+(\S+)\s+user\s+(\S+)\s+sys\s+(\d+)\s+maximum resident set size"
    times = re.search(pattern, text)
    require(times, text)
    real, user, system, rss = times.groups()
    return real, user, system, int(rss) * (1 if platform.system() == "Darwin" else 1024)


def invocation(driver, params, image, arm):
    command = ["/usr/bin/time", *timing(), "/usr/bin/nice", "-n", "16",
               driver, *params, "1", "build", image]
    if arm in ASSEMBLY:
        if arm == "core-optimal":
            env = band_env("a18-core-optimal")
        else:
            env = joint_env("off" if arm == "greedy" else "0", trace=False)
            env.update(TL_SUCCINCT_ASSEMBLY="off" if arm == "greedy" else arm.removeprefix("stable-"),
                       TL_SUCCINCT_LIVE="1")
        env["LC_ALL"] = "C"
    elif arm in BANDS:
        env = {**band_env(arm), "LC_ALL": "C"}
    else:
        budget, mode = ARMS[arm]
        env = {"TL_SUCCINCT_BUILD": mode, "TL_SUCCINCT_LEAVES": str(budget), "LC_ALL": "C"}
    p = subprocess.run(command, env=env, text=True, capture_output=True)
    require(p.returncode == 0, (p.returncode, p.stdout, p.stderr))
    meta = dict(kv.split("=") for kv in p.stdout.splitlines()[1].split()[1:])
    require(image.stat().st_size == int(meta["image"]), meta)
    digest = sha256(image.read_bytes()).hexdigest()
    image.unlink()
    return [*[meta[k] for k in (*TIMES, *COMPONENTS)], digest, *process(p.stderr)]


def replay(data, path, arms):
    sources = {}
    for name, (n, digest) in DUMPS.items():
        source = data / f"l4-pilot-{name}/rows.bin"
        require(sha256(source.read_bytes()).hexdigest() == digest, source)
        sources[name] = (f"@{source}", n)
    version = "assembly" if arms is ASSEMBLY else ("a11-64" if arms is ARMS else "a18-core-off")
    arms = list(arms)
    with tempfile.TemporaryDirectory() as temp:
        scratch = Path(temp)
        driver = assemble(scratch, version, "uniform")
        with path.open("x", newline="") as output:
            writer = csv.writer(output, lineterminator="\n")
            writer.writerow(FIELDS)
            for rd in range(len(arms) + 1):
                for i, fixture in enumerate(FIXTURES):
                    source, n = sources.get(fixture, (fixture, 1_000_000))
                    offset = (rd + i) % len(arms)
                    for slot, arm in enumerate(arms[offset:] + arms[:offset]):
                        row = invocation(driver, [source, str(n)], scratch / "image", arm)
                        writer.writerow([fixture, n, rd, slot, arm, *row])
                        output.flush()


def assembly_digests():
    expected = {}
    with (RESULTS / "build-a18.csv").open() as fp:
        for row in csv.DictReader(fp):
            if row["arm"] == "a18-core-optimal":
                expected[row["fixture"], "a18-core-optimal"] = row["sha256"]
            if row["arm"] == "a18-shared-optimal":
                expected[row["fixture"], "a20-off"] = row["sha256"]
    stable = {}
    for graph in FIXTURES:
        profile = choices(RESULTS / "a20-0" / f"{stem(graph)}.csv")
        stable[graph] = next(p["rows"] for p in profile if p["selected"])
    with (RESULTS / "bands/price-check.csv").open() as fp:
        for row in csv.DictReader(fp):
            if stable[row["fixture"]] == int(row["rows"]):
                expected[row["fixture"], "a20-0"] = row["sha256"]
    require(len(expected) == 3 * len(FIXTURES), "missing build digests")
    return expected


def audit(path, arms):
    pinned = assembly_digests() if arms is ASSEMBLY else {}
    retained = defaultdict(list)
    hashes, summary = {}, {}
    seats, tickets = set(), set()
    for name in FIXTURES:
        for arm in arms:
            version = ASSEMBLY.get(arm, arm)
            if arm in ARMS:
                version = "a11-64" if ARMS[arm][0] else "a5"
            meta, _ = read(RESULTS / version / f"{stem(name)}.csv")
            summary[name, arm] = meta
    with path.open(newline="") as source:
        records = csv.DictReader(source)
        require(tuple(records.fieldnames) == FIELDS, path)
        for row in records:
            name, arm = row["fixture"], row["arm"]
            seat, rd = int(row["slot"]), int(row["round"])
            require(0 <= rd <= len(arms) and 0 <= seat < len(arms), row)
            require((name, rd, seat) not in seats and (name, rd, arm) not in tickets, row)
            seats.add((name, rd, seat))
            tickets.add((name, rd, arm))
            expected = summary[name, arm]
            require(all(row[k] == expected[k] for k in ("n", *COMPONENTS)), row)
            require(all(int(row[k]) > 0 for k in (*TIMES, "process_rss_bytes")), row)
            require(all(float(row[f"process_{k}_s"]) >= 0 for k in ("real", "user", "sys")), row)
            if arm in ASSEMBLY:
                key = (name, ASSEMBLY[arm])
                require(row["sha256"] == pinned[key], row)
            elif arm in BANDS:
                key = (name, arm.split("-")[1], expected["band_mask"])
            else:
                key = (name, ARMS[arm][0])
            digest = row["sha256"]
            require(re.fullmatch("[0-9a-f]{64}", digest) and hashes.setdefault(key, digest) == digest, row)
            if rd:
                retained[name, arm].append(row)
    require(len(tickets) == len(FIXTURES) * len(arms) * (len(arms) + 1), path)
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(("fixture", "arm", "image", "median_build_ms", "median_million_edges_s",
                  "median_process_user_s", "median_process_sys_s", "median_process_rss_mib"))
    for (fixture, arm), batch in sorted(retained.items()):
        require(Counter(int(r["slot"]) for r in batch) == Counter(range(len(arms))), (fixture, arm))
        ms = median(int(r["build_ns"]) for r in batch) / 1e6
        rate = int(batch[0]["n"]) / (1000 * ms)
        stats = [median(float(r[f"process_{k}"]) for r in batch)
                 for k in ("user_s", "sys_s", "rss_bytes")]
        out.writerow((fixture, arm, batch[0]["image"], round(ms, 3), round(rate, 3),
                      round(stats[0], 4), round(stats[1], 4), round(stats[2] / 2**20, 3)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--output", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--chain", action="store_true", help="A18 recursive band study")
    mode.add_argument("--assembly", action="store_true", help="A22 joint build study")
    args = parser.parse_args()
    if bool(args.data) != bool(args.output):
        parser.error("replay needs both --data and --output")
    arms, name = ARMS, "build-a11.csv"
    if args.chain:
        arms, name = BANDS, "build-a18.csv"
    if args.assembly:
        arms, name = ASSEMBLY, "build-a22.csv"
    if args.output:
        replay(args.data, args.output, arms)
    audit(args.output or RESULTS / name, arms)
