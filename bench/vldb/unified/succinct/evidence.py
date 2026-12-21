"""Audit all archived counters, or replay one revision into a new directory."""

import argparse
import csv
import hashlib
import os
from pathlib import Path
import platform
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
A12 = "cf80d0ff52162db3c066bb58c07ac4a44ed69d44"
A14 = "1a0d21555776f6637e58459db7e21d13a8fd20bd"
SLICES = {
    "a12-signed-64": A12,
    "a12-signed-256": A12,
    "a12-priced-256": A12,
    "a12-priced-4096": A12,
    **{f"{build}-{policy}": A14
       for build in ("a14word", "a14")
       for policy in ("signed-64", "priced-256", "priced-4096")},
}
A15 = "f79b7dc148f9ab30d3780e617d6b92788dd666fc"
A16 = "abe48e11dddc3b607f967ed790d6a94cad11df6c"
DIRECTORIES = {
    **{f"a15-{policy}": A15 for policy in ("off", "degree", "uniform", "adaptive")},
    "a16-adaptive": A16,
    "a16-pruned": A16,
}
A17 = "3f7a5115acb4ab2262f22d36f65f45526170d7e8"
ENVELOPES = {f"a17-{mode}": A17 for mode in ("off", "shared", "all")}
A18 = "026d5d9550be87e447d39e9449666239428633ab"
BANDS = {
    f"a18-{arm}-{policy}": A18
    for arm in ("core", "shared")
    for policy in ("off", "one", "optimal")
}
A20 = "5cbb8bcd18a96d5a01a8aef81246e2b7d7e93e2e"
JOINT = {f"a20-{extra}": A20 for extra in ("off", "0", "1", "5")}
A21 = "c3b9c5b2d71a44e0e46bafad23ea796db2a97085"
LIVE = {f"a21-{on}": A21 for on in ("0", "1")}
A23 = "b690b04b3921079624a1dfcb654b885ac200f40e"
A24 = "e9d16eb72c4790b72d98acb791d56b07ba8d7b78"
QUOTIENT = {
    f"{arm}-{r}": revision
    for arm, revision in (("a23", A23), ("a24", A24))
    for r in ("off", "1", "3", "5", "8")
}
ASSEMBLY_DRIVER = "225603d4479db89bb8301117eabf9fb7af957d8d"
PRICE_DRIVER = "67489e2e0e6105bb9d662ea5e718a291c2caff70"
REVISIONS = {
    "a1": "2f54243570f4301b9beadb9ac18659e2ab93a4aa",
    "a2": "c4e246349cb642d75965cc6687d12b4d992bd9a4",
    "a3": "9145746e1eb25498e04584a64630537c0c43308e",
    "a4": "b5da5fdc84b0b6d53eb728ef64718bb96bf5719a",
    "a5": "22e82ff2a41d9b832b027abc4d87f5bc6a757dc2",
    "a8-64": "00dba0d9a6d860ee14be9206b89efece55dca859",
    "a9-64": "daa6cb109b72861e7cc06a902819386108acc42d",
    "a10-64": "1fc1cd87d0b5fc69c51a25627ce35dda5f14c3a4",
    "a11-64": "349dd13b2895d15116029e258f2b22baff6d887b",
    **SLICES,
    **DIRECTORIES,
    **ENVELOPES,
    **BANDS,
    **JOINT,
    **LIVE,
    **QUOTIENT,
}
SCALE = {
    "a5-10m": REVISIONS["a5"],
    "a6-10m": "f36e769789e85b4d49515c55234ba60192b6a650",
    "a11-10m": REVISIONS["a11-64"],
}
DUMP_DRIVER = "7751863f5ffbec62007f1aacb4762764bdfb79bf"
DUMPS = {
    "ontology": (
        71_496,
        "14de55904eca82e8a19ae33e36ebccad2ed065ad2cd2486c8a8ee0a61699b5b2",
    ),
    "citations": (
        352_807,
        "b6f7c27db363f9d190d9a806a1bc421b60b206ca18c9f036b4ee601786014e4a",
    ),
}
SYNTHETIC = ("uniform", "repeated", "skew", "tagged", "sparse")
COUNTERS = ("calls", "matched", "read_bytes", "decoded", "sorted", "buffered")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def read(path):
    metadata = {}
    rows = {}
    with path.open(encoding="utf-8") as stream:
        for row in csv.DictReader(line for line in stream if not line.startswith("#")):
            key = row.pop("operation")
            require(key not in rows, (path, key, "duplicate operation"))
            rows[key] = {k: int(v) for k, v in row.items()}
    for line in path.read_text(encoding="utf-8").splitlines()[:2]:
        metadata.update(item.split("=", 1) for item in line.split()[1:])
    return metadata, rows


def audit(path, fixture, version):
    meta, rows = read(path)
    n, q = (DUMPS[fixture][0], 512) if fixture in DUMPS else (1_000_000, 128)
    if version in SCALE:
        require(fixture == "uniform", path)
        n = 10_000_000
    require((int(meta["n"]), int(meta["probes"])) == (n, q), path)
    size = sum(int(meta[k]) for k in ("payload", "navigation", "framing", "replicas"))
    partial = version in QUOTIENT and not version.endswith("-off")
    require(size == int(meta["image"]) and (int(meta["replicas"]) > 0) == partial, path)
    require(meta["metered"] == "true" and len(rows) == 24, path)
    for op, r in rows.items():
        require(0 <= r["p50_ns"] <= r["p95_ns"] <= r["p99_ns"] <= r["ns"], (path, op))
        require(all(value >= 0 for value in r.values()), (path, op))
    families = (SLICES, DIRECTORIES, ENVELOPES, BANDS, JOINT, LIVE, QUOTIENT)
    leaves = version.endswith("-64") or any(version in family for family in families)
    for order in ("spo", "sop", "pso", "pos", "osp", "ops"):
        r = rows[f"scan_{order}"]
        require(r["calls"] == 1 and r["decoded"] == r["matched"] == n, path)
        if leaves:
            require(r["buffered"] >= n, path)
        elif version in ("a6-10m", "a11-10m"):
            require(r["buffered"] >= n and (r["sorted"] > 0) == (order != "pso"), path)
        elif version == "a5":
            require(r["buffered"] >= n and (r["sorted"] > 0) == (order != "spo"), path)
        else:
            require(r["sorted"] == r["buffered"] == (n if order in ("sop", "osp") else 0), path)
    for label in ("sp", "so", "po"):
        for name in ("adjacency", "seek", "count", "contains", "intersect", "common"):
            r = rows[f"{name}_{label}"]
            require(r["calls"] == q, (path, name, label))
            materialized = name in ("adjacency", "seek")
            if leaves and name == "seek":
                require(r["decoded"] >= r["matched"], path)
            elif leaves and label == "so" and name in ("intersect", "common"):
                require(r["decoded"] == 0 or r["decoded"] >= r["matched"], path)
            else:
                require(r["decoded"] == (r["matched"] if materialized else 0), path)
            if name in ("seek", "contains"):
                require(r["matched"] == q, path)
            if leaves:
                if label in ("sp", "po") and name == "common":
                    require(r["sorted"] == 0 and r["buffered"] == 0, path)
            elif label == "sp" or (label == "po" and version != "a1"):
                require(r["sorted"] == 0 and r["buffered"] == 0, path)
        for a, b in (("adjacency", "count"), ("intersect", "common")):
            require(rows[f"{a}_{label}"]["matched"] == rows[f"{b}_{label}"]["matched"], path)
    return {op: tuple(row[k] for k in COUNTERS) for op, row in rows.items()}


def stem(fixture):
    return fixture if fixture in DUMPS else f"{fixture}-1000000"


def choices(path):
    options = []
    for line in path.with_suffix(".time").read_text().splitlines():
        if line.startswith("choice "):
            record = {k: int(v) for k, v in (item.split("=") for item in line.split()[1:])}
            require(list(record) == ["rows", "support", "residual", "mask", "bytes", "selected"], path)
            require(all(v >= 0 for v in record.values()) and record["selected"] in (0, 1), path)
            options.append(record)
    return options


def audit_joint(path, policy):
    options = choices(path)
    meta, _ = read(path)
    if policy == "off":
        expected, _ = read(RESULTS / "a18-shared-optimal" / path.name)
        require(not options and all(meta[k] == expected[k] for k in
                                    ("image", "payload", "navigation", "framing", "band_mask")), path)
        return
    core, _ = read(RESULTS / "a18-core-optimal" / path.name)
    require(options and options[0]["rows"] == options[0]["support"] == 0, path)
    root = options[0]
    require(root["bytes"] == int(core["image"]) and root["mask"] == int(core["band_mask"]), path)
    require(root["residual"] == int(meta["n"]) and options[-1]["rows"] <= 256, path)
    for previous, item in zip(options, options[1:]):
        require(previous["rows"] < item["rows"] and previous["support"] <= item["support"] and
                previous["residual"] > item["residual"], path)
        require(item["support"] <= root["residual"] - item["residual"], path)
    minimum = min(r["bytes"] for r in options)
    expected = max((r for r in options if r["bytes"] * 100 <= minimum * (100 + int(policy))),
                   key=lambda r: r["rows"])
    require([r for r in options if r["selected"]] == [expected], path)
    require(expected["bytes"] == int(meta["image"]) and expected["mask"] == int(meta["band_mask"]), path)
    original = choices(RESULTS / "a20-0" / path.name)
    require([r | {"selected": 0} for r in original] == [r | {"selected": 0} for r in options], path)


def audit_quotient(path, fixture, version, counters):
    arm, policy = version.split("-")
    meta, _ = read(path)
    baseline = RESULTS / "a21-1" / path.name
    reference = audit(baseline, fixture, "a21-1")
    core, _ = read(baseline)
    require(all(meta[k] == core[k] for k in ("payload", "navigation", "band_mask")), path)
    header = int(meta["framing"]) - int(core["framing"])
    allowed = (16, 32) if arm == "a24" else (16,)
    require(header in ((0,) if policy == "off" else allowed), path)
    changed = {op for op in counters if counters[op] != reference[op]}
    require(changed == (set() if policy == "off" else {"intersect_po", "common_po"}), (path, changed))
    if policy != "off":
        n = next(item["residual"] for item in choices(baseline) if item["selected"])
        leading = next(line for line in baseline.read_text().splitlines() if line.startswith("# order=spo "))
        upper = int(leading.split()[2].split("=")[1])
        # All seven selected residuals stay in their original width class.
        bits = (upper - 1).bit_length() - int(policy)
        raw = ((n * bits + 63) // 64) * 8
        if header == 32:
            require(int(meta["replicas"]) + 16 < raw, path)
        else:
            require(int(meta["replicas"]) == raw, path)
            if arm == "a24":
                plain = RESULTS / f"a23-{policy}" / path.name
                require(audit(plain, fixture, f"a23-{policy}") == counters, path)


def audit_all():
    for fixture in (*SYNTHETIC, *DUMPS):
        expected = None
        ranked_reference = None
        for version in REVISIONS:
            path = RESULTS / version / f"{stem(fixture)}.csv"
            counters = audit(path, fixture, version)
            require("maximum resident set size" in path.with_suffix(".time").read_text(), path)
            outputs = {op: values[:2] for op, values in counters.items()}
            if expected is None:
                expected = outputs
            require(outputs == expected, (fixture, version, "result divergence"))
            if version in QUOTIENT:
                audit_quotient(path, fixture, version, counters)
            if version in LIVE:
                audit_joint(path, "0")
                original = RESULTS / "a20-0" / path.name
                reference = audit(original, fixture, "a20-0")
                changed = {op for op in counters if counters[op] != reference[op]}
                if version == "a21-1" and fixture == "repeated":
                    require(changed == {"common_sp"}, (path, changed))
                    require(counters["common_sp"][2] < reference["common_sp"][2], path)
                else:
                    require(not changed, (path, changed))
            if version in JOINT:
                audit_joint(path, version.split("-")[1])
            if version in BANDS:
                release, base, plan = version.split("-")
                meta, _ = read(path)
                cuts = int(meta["band_mask"])
                require(cuts >= 0 and cuts % 2 == 0 and (plan != "one" or cuts.bit_count() <= 1), path)
                flat = f"{release}-{base}-off"
                root, flat_rows = read(RESULTS / flat / path.name)
                if plan == "off":
                    require(cuts == 0, path)
                else:
                    previous = flat if plan == "one" else f"{release}-{base}-one"
                    comparison, _ = read(RESULTS / previous / path.name)
                    require(int(meta["image"]) <= int(comparison["image"]), path)
                if cuts:
                    require(int(meta["image"]) < int(root["image"]), path)
                    require(int(meta["framing"]) == int(root["framing"]) + 16, path)
                else:
                    require(meta["image"] == root["image"], path)
                    require(all(row == tuple(flat_rows[op][k] for k in COUNTERS)
                                for op, row in counters.items()), (path, "fallback work diverged"))
                if base == "shared" and plan == "off":
                    original = RESULTS / "a17-shared" / path.name
                    require(counters == audit(original, fixture, "a17-shared"), path)
                    require(read(original)[0]["image"] == meta["image"], path)
            if version in ENVELOPES:
                meta, _ = read(path)
                control, _ = read(RESULTS / "a16-pruned" / path.name)
                require(all(meta[k] == control[k] for k in ("image", "payload", "navigation", "framing")), path)
                require(0 <= int(meta["singletons"]) <= int(meta["exact_classes"]) <= 256, path)
                require(version == "a17-all" or int(meta["exact_classes"]) == 0, path)
                enabled = version != "a17-off" and fixture in ("repeated", "citations")
                require((int(meta["envelope_bytes"]) > 0) == enabled, path)
            if version in DIRECTORIES:
                target = "a14-priced-256" if version == "a15-off" else "a15-degree"
                expected_image, _ = read(RESULTS / target / path.name)
                meta, _ = read(path)
                if version == "a16-pruned":
                    require(int(meta["image"]) <= int(expected_image["image"]), path)
                else:
                    require(all(meta[k] == expected_image[k] for k in ("image", "payload", "navigation", "framing")),
                            (fixture, version, "code plan changed the byte budget"))
                original, _ = read(RESULTS / "a14-priced-256" / path.name)
                require(meta["payload"] == original["payload"], (fixture, version, "payload changed"))
            if version.startswith("a14"):
                control = RESULTS / ("a12-" + version.split("-", 1)[1]) / path.name
                meta, _ = read(path)
                original, _ = read(control)
                require(all(meta[k] == original[k] for k in ("image", "payload", "navigation", "framing")),
                        (fixture, version, "certificate changed the image size"))
            if version in ("a9-64", "a10-64", "a11-64"):
                meta, _ = read(path)
                facts = counters, tuple(meta[k] for k in ("image", "payload", "navigation", "framing"))
                if ranked_reference is None:
                    ranked_reference = facts
                require(facts == ranked_reference, (fixture, version, "assembly changed the index"))
    for version, fixture in (("a1", "ontology"), ("a4", "repeated"), ("a4", "sparse"), ("a8-64", "citations")):
        replay_path = RESULTS / "replay" / f"{stem(fixture)}.csv"
        original = RESULTS / version / replay_path.name
        require(audit(replay_path, fixture, version) == audit(original, fixture, version), replay_path)
    scale = []
    for version in SCALE:
        path = RESULTS / "scale" / f"{version.partition('-')[0]}.csv"
        counters = audit(path, "uniform", version)
        scale.append({op: values[:2] for op, values in counters.items()})
    require(all(result == scale[0] for result in scale), "10M output mismatch")
    total = (len(SYNTHETIC) + len(DUMPS)) * len(REVISIONS) + len(SCALE)
    print(f"Audited {total} original runs, {total * 24} operation records and 4 replays.")


def git(*arguments):
    return subprocess.check_output(["git", *arguments], cwd=HERE)


def assemble(directory, version, fixture):
    # Recompile the archived module, leaving the checkout untouched. Only
    # the standalone driver changed to support reading native dumps.
    (directory / "succinct").mkdir()
    drivers = {"joint-proof": PRICE_DRIVER, "assembly": ASSEMBLY_DRIVER}
    src = (REVISIONS | SCALE | drivers)[version]
    base = "bench/vldb/unified"
    paths = git("ls-tree", "-r", "--name-only", src, "--", f":/{base}")
    root = Path(git("rev-parse", "--show-toplevel").decode().strip())
    for raw in paths.decode().splitlines():
        path = Path(raw)
        if not path.is_relative_to(base):
            path = (HERE / path).resolve().relative_to(root)
        if path.suffix != ".rs":
            continue
        rel = path.relative_to(base)
        revision = src
        if fixture in DUMPS and version in ("a1", "a2") and path.name == "main.rs":
            revision = DUMP_DRIVER
        (directory / rel).parent.mkdir(parents=True, exist_ok=True)
        (directory / rel).write_bytes(git("show", f"{revision}:{path}"))
    exe = directory / "driver"
    subprocess.run(
        [
            "rustc", "+1.100.0", "--edition=2021", "-Dwarnings", "-O",
            "-Ccodegen-units=1", directory / "succinct/main.rs", "-o", exe,
        ],
        check=True,
    )
    return exe


def band_env(version):
    _, base, policy = version.split("-")
    env = dict(TL_SUCCINCT_CHAIN=policy, TL_SUCCINCT_SEEK="pair", TL_SUCCINCT_BUILD="fused")
    if base == "shared":
        env.update(TL_SUCCINCT_LEAVES="256", TL_SUCCINCT_SLICES="priced",
                   TL_SUCCINCT_CERTIFICATES="rows", TL_SUCCINCT_INTERSECT="word",
                   TL_SUCCINCT_DIRECTORY="pruned", TL_SUCCINCT_ENVELOPE="shared")
    return env


def joint_env(goal, trace=True):
    env = band_env("a18-shared-optimal")
    env.update(TL_SUCCINCT_ROUTING="fused", TL_SUCCINCT_JOINT=goal)
    if trace:
        env["TL_SUCCINCT_TRACE_CHOICE"] = "1"
    return env


def quotient_env(policy):
    env = joint_env("0", trace=False)
    env.update(TL_SUCCINCT_ASSEMBLY="both", TL_SUCCINCT_LIVE="1", TL_SUCCINCT_QUOTIENT=policy)
    return env


def replay(version, fixture, source, output):
    expected = RESULTS / version / f"{stem(fixture)}.csv"
    if version in SCALE:
        require(fixture == "uniform", "10M case requires uniform")
        expected = RESULTS / "scale" / f"{version.partition('-')[0]}.csv"
        params = ["uniform", "10000000", "128"]
    elif fixture in DUMPS:
        n, digest = DUMPS[fixture]
        require(source and hashlib.sha256(source.read_bytes()).hexdigest() == digest, "dump SHA-256")
        params = [f"@{source}", str(n), "512"]
    else:
        params = [fixture, "1000000", "128"]
    output.mkdir(parents=True, exist_ok=False)
    path = output / expected.name
    with tempfile.TemporaryDirectory() as scratch:
        exe = assemble(Path(scratch), version, fixture)
        timing = "-l" if platform.system() == "Darwin" else "-v"
        with path.open("xb") as out, path.with_suffix(".time").open("xb") as err:
            env = {k: v for k, v in os.environ.items() if not k.startswith("TL_SUCCINCT_")}
            if version in QUOTIENT:
                env.update(quotient_env(version.split("-")[1]))
                if version.startswith("a24-"):
                    env["TL_SUCCINCT_PHASE"] = "ef"
            elif version in LIVE:
                env.update(joint_env("0"), TL_SUCCINCT_LIVE=version.split("-")[1])
            elif version in JOINT:
                env.update(joint_env(version.split("-")[1]))
            elif version in BANDS:
                env.update(band_env(version))
            elif version in DIRECTORIES or version in ENVELOPES:
                env.update(TL_SUCCINCT_LEAVES="256", TL_SUCCINCT_SLICES="priced",
                           TL_SUCCINCT_SEEK="pair", TL_SUCCINCT_BUILD="fused",
                           TL_SUCCINCT_CERTIFICATES="rows", TL_SUCCINCT_INTERSECT="word",
                           TL_SUCCINCT_DIRECTORY="pruned" if version in ENVELOPES else version.split("-")[1])
                if version in ENVELOPES:
                    env["TL_SUCCINCT_ENVELOPE"] = version.split("-")[1]
            elif version in SLICES:
                build, variant, budget = version.split("-")
                env.update(TL_SUCCINCT_LEAVES=budget, TL_SUCCINCT_SLICES=variant,
                           TL_SUCCINCT_SEEK="pair", TL_SUCCINCT_BUILD="fused")
                if build in ("a14word", "a14"):
                    env["TL_SUCCINCT_INTERSECT"] = "word"
                if build == "a14":
                    env["TL_SUCCINCT_CERTIFICATES"] = "rows"
            elif version.endswith("-64"):
                env["TL_SUCCINCT_LEAVES"] = "64"
            if version == "a11-10m":
                env["TL_SUCCINCT_BUILD"] = "packed"
            if version in ("a10-64", "a11-64"):
                env["TL_SUCCINCT_BUILD"] = "ranked" if version == "a10-64" else "fused"
            if version in ("a9-64", "a10-64", "a11-64"):
                env["TL_SUCCINCT_SEEK"] = "pair"
            subprocess.run(
                ["/usr/bin/time", timing, "nice", "-n", "16", exe, *params],
                stdout=out, stderr=err, env=env, check=True,
            )
    require(audit(path, fixture, version) == audit(expected, fixture, version), "counter mismatch")
    m, _ = read(path)
    original, _ = read(expected)
    for k in ("image", "payload", "navigation", "replicas", "framing"):
        require(m[k] == original[k], f"image mismatch {k}")
    if version in BANDS:
        require(m["band_mask"] == original["band_mask"], "different split")
    if version in JOINT or version in LIVE:
        audit_joint(path, "0" if version in LIVE else version.split("-")[1])
    print(f"Replayed {version} {fixture} with identical work counts and image size.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", choices=REVISIONS | SCALE)
    parser.add_argument("--fixture", choices=(*SYNTHETIC, *DUMPS))
    parser.add_argument("--dump", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    audit_all()
    if args.revision or args.fixture or args.output or args.dump:
        if not all((args.revision, args.fixture, args.output)):
            parser.error("replay needs --revision, --fixture and --output")
        replay(args.revision, args.fixture, args.dump, args.output)
