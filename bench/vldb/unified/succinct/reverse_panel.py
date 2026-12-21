"""Audit directional experiments, optionally rebuild and replay one panel."""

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

from evidence import DUMPS, HERE, RESULTS, band_env, joint_env, quotient_env, read, require
import cover_score

NATIVE = "a0a97a7ac4f015b44cf0211fc72bf8ec2d7877ba"
LIFT = "0a47a2abe4d57a216e6e5a6fcefb093befa17e47"
SIGNED = "cf80d0ff52162db3c066bb58c07ac4a44ed69d44"
PRUNED = "frontier-a16-forward"
ENVELOPE = "frontier-a17-forward"
FORWARD = {
    ENVELOPE: "c70006f254db6fbf1f3406cc92a430b76b2533ea",
    "frontier-a15-forward": "83265be2579bc4085bd919e725b7fafac50a88b6",
    PRUNED: "a9831e6f3d20a815aae9572e5e245a3d9780614a",
}
CHAINS = {
    f"frontier-a19-{base}-{axis}": "7dc845864c2d224d80b1d7aea5ba35728da8399a"
    for base in ("core", "shared")
    for axis in ("spo", "pos")
}
QUOTIENT = "frontier-a25-quotient-pos"
GUIDES = {
    "Succinct": "a24-off",
    "Greedy": "a20-off",
    "PackedOne": "a23-1",
    "LiftedOne": "a24-1",
    "LiftedThree": "a24-3",
}
FRONTIERS = {
    QUOTIENT: "5e55590234d5602a1bd1295203b28109388a1a84",
    **CHAINS,
    **FORWARD,
    "frontier-a13-priced": "a2302a042734566d907fd78d1ff5526584ae0958",
    "frontier-a12-signed": SIGNED,
    "frontier-a12-priced": SIGNED,
    "frontier-a9": "daa6cb109b72861e7cc06a902819386108acc42d",
    "frontier-a8": "e2382cfa99d6b76aac3fe20b29aa623418597057",
}
STUDIES = {
    **FRONTIERS,
    "a4": "7d2fc03b618eddf3fc99f3002e6f12e334f0230d",
    "a7-auto": LIFT,
    "a7-all": LIFT,
    "a8-64": "00dba0d9a6d860ee14be9206b89efece55dca859",
}
DICTIONARIES = {
    "ontology": "536c4456577c3de223598a88dc244f60d66e5cfed1875ac1dea202816a10afe1",
    "citations": "18203730d3ecc548872a10aa40af161ba00a99251aab998066ea221ce9d59ece",
}


def plan(cycles, study):
    forward = study in FORWARD or study in CHAINS and study.endswith('-spo') or study in ('objects-spo', 'paired-spo', 'fork-spo', 'ternary-spo', 'closure-spo', 'local-spo')
    count = {"edge", "overlap", "skew", "heavy"}
    seek = {"hit", "bound", "heavy"}
    arms = {"Native", "Succinct", "Array"}
    if cycles:
        ranks = {"r1_16", "r17_64", "r65_256", "r257_1024", "rest"}
        seek.update(ranks)
        count.update(ranks | {"r1_16_rest"})
        arms.add("Dense")
        if study in ("local-pos", "local-spo"):
            arms.update(f"Closure({k})" for k in ("Ternary", "Free", "Local0", "Toll64", "Local64"))
        elif study in ("closure-pos", "closure-spo"):
            arms.update(f"Closure({k})" for k in ("Ternary", "Ordinal64", "Free", "Toll64", "Toll512"))
        elif study in ("ternary-pos", "ternary-spo"):
            arms.update(f"Prefix({k})" for k in ("OldRank", "OldPlan", "FixedPlan", "NewRank", "NewPlan"))
        elif study == "forkjoin-pos":
            arms.update({"ForkRank", "ForkFull", "ForkLocal", "ForkMerge", "ForkPlan"})
        elif study in ("fork-pos", "fork-spo"):
            arms.update({"Binary", "Branch", "BranchPrice", "ObjectDirect", "BranchCombined"})
        elif study in ("paired-pos", "paired-spo"):
            arms.update({"Pair6", "PairBalanced", "Pair12", "ObjectDirect", "Pair15"})
        elif study in ("objects-pos", "objects-spo"):
            arms.update({"Ordinal", "Objects", "ObjectRanks", "ObjectDirect", "SignedDirect"})
        elif study == "aligned-pos":
            arms.update({"Ordinal", "Signed", "SignedOrdinal", "SharedRanks", "Lattice"})
        elif study == QUOTIENT:
            arms.update(GUIDES)
        elif study in CHAINS:
            arms.update({"Optimal", "Near", "Route", "Fused"})
        elif study == ENVELOPE:
            arms.update({"Pruned", "Shared", "All"})
        elif forward:
            arms.update({"Pruned" if study == PRUNED else "Degree", "Uniform", "Adaptive"})
        else:
            arms.update({"Leaves16", "Leaves64", "Leaves256"})
    else:
        count.add("self")
        seek.update({"missing", "after"})
    return {
        **{f"count_{g}": arms | {"Gallop"} for g in count},
        **{f"seek_{g}": arms for g in seek},
        **({"degree_edge": arms, "degree_heavy": arms} if forward else {}),
    }


def inspect(path, probes, cycles=None, study=None):
    by_arm = defaultdict(list)
    with path.open() as stream:
        rows = list(csv.DictReader(line for line in stream if not line.startswith("#")))
    expected = plan(cycles, study)
    required = {g: cycles * len(arms) if cycles else 12 for g, arms in expected.items()}
    require(len(rows) == sum((required[g] + 1) * len(a) for g, a in expected.items()), path)
    seen, slots = set(), set()
    answers = {}
    for r in rows:
        strategy, group, rd = r["strategy"], r["group"], int(r["round"])
        count = group.startswith("count_")
        require(group in expected and strategy in expected[group], (path, group, strategy))
        require(int(r["calls"]) == probes and 0 <= rd <= required[group], path)
        ticket = (strategy, group, rd)
        seat = (int(r["slot"]), group, rd)
        require(ticket not in seen and seat not in slots and 0 <= seat[0] < len(expected[group]), ticket)
        seen.add(ticket)
        slots.add(seat)
        shape = (int(r["nonempty"]), int(r["matched"]))
        require(answers.setdefault(group, shape) == shape, (path, group, "divergence"))
        require(0 <= shape[0] <= probes and shape[0] <= shape[1], path)
        require(int(r["native_direct"]) + int(r["native_fallback"]) == (
            probes if strategy == "Native" and count else 0
        ), (path, ticket, "dispatch"))
        measured = strategy not in {"Native", "Dense", "Array", "Gallop"}
        require(measured == bool(r["read_bytes"]), path)
        times = tuple(int(r[k]) for k in ("p50_ns", "p95_ns", "p99_ns", "max_ns", "ns"))
        require(times == tuple(sorted(times)), (path, ticket, "timings"))
        if rd:
            by_arm[strategy, group].append(r)
    require(answers["seek_hit"][0] == probes, path)
    for (strategy, group), records in by_arm.items():
        k = len(expected[group])
        balance = Counter(int(r["slot"]) for r in records)
        require(balance == Counter({slot: required[group] // k for slot in range(k)}), (path, group))
        require(len({r["read_bytes"] for r in records}) == 1, (strategy, group))
    return by_arm, answers


def check_budgets(path, graph, probes, cycles, study):
    lines = path.read_text().splitlines()[:6 if study in CHAINS or study == QUOTIENT else 5]
    meta = [dict((k, int(v)) for k, v in (t.split("=") for t in line.split()[1:])) for line in lines]
    n = DUMPS[graph][0]
    require(meta[-1]["triples"] == n and meta[-1]["queries"] == probes, path)
    require(meta[-1]["rounds"] == cycles, path)
    if study == QUOTIENT:
        return check_guides(path, graph, meta)
    if study in CHAINS:
        return check_chain(path, graph, meta, study)
    if study in FORWARD:
        require(meta[3]["dense_spo_allocated"] > 0 and meta[-1]["spo_only_allocated"] > 0, path)
        with (path.parent.parent / f"{graph}.images.csv").open() as stream:
            manifest = list(csv.DictReader(stream))
        require([r["policy"] for r in manifest] == list(variants(study)), path)
        require(int(manifest[0]["bytes"]) == meta[-1]["succinct_bytes"], path)
        published = RESULTS / "frontier" / study.removeprefix("frontier-") / f"{graph}.images.csv"
        with published.open() as archived:
            require(list(csv.DictReader(archived)) == manifest, (path, "image digest mismatch"))
        if study == ENVELOPE:
            original = RESULTS / "frontier/a16-forward" / f"{graph}.images.csv"
            with original.open() as stream:
                baseline = list(csv.DictReader(stream))
            require(manifest[:2] == baseline[:2], (path, "pruned parity"))
            require(all(r["sha256"] == baseline[1]["sha256"] for r in manifest[2:]), path)
            require(meta[0]["envelope"] == 0 and meta[1]["envelope"] == meta[2]["envelope"], path)
            require(meta[0]["exact"] == meta[1]["exact"] == meta[1]["singletons"] == 0, path)
            require(0 <= meta[2]["singletons"] <= meta[2]["exact"] <= 256, path)
            require((meta[1]["envelope"] > 0) == (graph == "citations"), path)
        if graph == "ontology":
            require(len({r["sha256"] for r in manifest}) == 1, (path, "mixed predicates must decline"))
        elif study == ENVELOPE:
            require(all(r["magic"] == "TLSUCC07" for r in manifest[1:]), path)
            cover_score.audit_envelopes(path.parent.parent / "envelopes.csv")
        else:
            require(manifest[0]["magic"] == "TLSUCC05", path)
            require(all(r["magic"] == "TLSUCC06" for r in manifest[2:]), path)
            if study == PRUNED:
                require(manifest[1]["magic"] == "TLSUCC07", path)
                require(int(manifest[1]["bytes"]) < int(manifest[2]["bytes"]), path)
                cover_score.audit(path.parent.parent / "cover.csv")
            else:
                require(manifest[1]["bytes"] == manifest[2]["bytes"], path)
        require(len({r["bytes"] for r in manifest[2:]}) == 1, path)
        for i, row in enumerate(meta[:3]):
            require(row["mode"] == i and row["image"] == int(manifest[i+1]["bytes"]), path)
            require(0 <= row["masks"] <= 256 and 0 <= row["support"] <= row["edges"] <= n, path)
        return meta[:4]
    require(meta[3]["dense_pos_allocated"] > 0, path)
    for limit, r in zip((16, 64, 256), meta):
        require(r["budget"] == limit and 0 <= r["masks"] <= limit, path)
        require(r["image"] > 0 and 0 <= r["support"] <= r["edges"] <= n, path)
        if study.endswith(("-signed", "-priced")):
            require(r["dense"] + r["included"] + r["excluded"] == r["masks"], path)
            require(8 * r["masks"] <= r["slice_bytes"] <= r["image"], path)
        if study.endswith("-priced"):
            require(r["slice_bytes"] <= n, path)
        else:
            require(r["masks"] * 8 * ((r["support"] + 63) // 64) <= n, path)
    return meta[:4]


def summarize(directory, out, study):
    frontier = study in FRONTIERS
    table = csv.writer(out, lineterminator="\n")
    table.writerow((
        "policy", "fixture", "group", "arm", "calls_per_round", "nonempty", "matched",
        "median_ns", "median_p50_ns", "median_p95_ns", "median_p99_ns", "read_bytes",
        "accepted_across_rounds", "fallback_across_rounds",
    ))
    for name in DUMPS:
        reference = None
        for policy in (("full",) if frontier else ("default", "packed")):
            path = directory / policy / f"{name}.csv"
            by_arm, answers = inspect(path, 512, 2 if frontier else None, study)
            if frontier:
                smoke = directory / "smoke" / f"{name}.csv"
                inspect(smoke, 32, 1, study)
                require(check_budgets(smoke, name, 32, 1, study) == check_budgets(path, name, 512, 2, study), name)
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
        if not frontier and (directory / "smoke").exists():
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
    archive(source, STUDIES[study], [f"{base}/succinct", f"{base}/contract.rs"])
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
    if study in FORWARD or study in CHAINS or study == QUOTIENT:
        subprocess.run([*compile_args[:6], source / base / "succinct/main.rs", "-o", path / "standalone"], check=True)
    return exe


def variants(study):
    if study == ENVELOPE:
        return ("off", "pruned", "shared", "all")
    return ("off", "pruned" if study == PRUNED else "degree", "uniform", "adaptive")


def forward_images(scratch, output, source, name, builder, env, study):
    images = []
    with (output / f"{name}.images.csv").open("x") as stream:
        table = csv.writer(stream, lineterminator="\n")
        table.writerow(("policy", "bytes", "magic", "sha256"))
        for policy in variants(study):
            path = scratch / f"{name}.{policy}.img"
            directory = "pruned" if policy in ("shared", "all") else policy
            subprocess.run([
                "/usr/bin/nice", "-n", "16", builder, f"@{source}", str(DUMPS[name][0]), "512", "build", path,
            ], stdout=sys.stderr, check=True, env={**env, "TL_SUCCINCT_DIRECTORY": directory})
            data = path.read_bytes()
            table.writerow((policy, len(data), data[:8].decode(), sha256(data).hexdigest()))
            images.append(path)
    if study == ENVELOPE and name == "citations":
        cover_score.record_envelopes(source, images[1], output / "envelopes.csv")
    if study == PRUNED and name == "citations":
        cover_score.record(source, dict(zip(variants(study), images, strict=True)), output / "cover.csv")
    return images


def forward_controls(temp, output, data, exe, builder, study):
    for name, (_, expected) in DUMPS.items():
        case = data / f"l4-pilot-{name}"
        require(sha256((case / "rows.bin").read_bytes()).hexdigest() == expected, name)
        require(sha256((case / "db/dictionary.unified").read_bytes()).hexdigest() == DICTIONARIES[name], name)
        env = dict(RAYON_NUM_THREADS="1", TMPDIR=str(temp), TL_SUCCINCT_BUILD="fused",
                   TL_SUCCINCT_SLICES="priced", TL_SUCCINCT_LEAVES="256", TL_SUCCINCT_SEEK="pair",
                   TL_SUCCINCT_INTERSECT="word", TL_SUCCINCT_CERTIFICATES="rows")
        panel = {PRUNED: "pruned", ENVELOPE: "envelope"}.get(study, "forward")
        images = forward_images(temp, output, case / "rows.bin", name, builder, env, study)
        for label, q, cycles in (("smoke", "32", "1"), ("full", "512", "2")):
            dest = output / label
            dest.mkdir(exist_ok=True)
            timing = "-l" if platform.system() == "Darwin" else "-v"
            with (dest / f"{name}.csv").open("xb") as out, (dest / f"{name}.time").open("xb") as err:
                subprocess.run(["/usr/bin/time", timing, "/usr/bin/nice", "-n", "16", exe,
                                case / "rows.bin", case / "db", q, cycles, panel, *images],
                               env=env, stdout=out, stderr=err, check=True)


def check_chain(path, graph, meta, study):
    base, axis = study.split("-")[-2:]
    require(meta[4][f"dense_{axis}_allocated"] > 0 and meta[-1][f"{axis}_only_allocated"] > 0, path)
    with (path.parent.parent / f"{graph}.images.csv").open() as stream:
        manifest = list(csv.DictReader(stream))
    require([r["policy"] for r in manifest] == ["off", "optimal"], path)
    with (RESULTS / "build-a18.csv").open() as stream:
        known = {(r["arm"], r["sha256"]) for r in csv.DictReader(stream) if r["fixture"] == graph}
    for row in manifest:
        arm = f"a18-{base}-{row['policy']}"
        require((arm, row["sha256"]) in known, (path, arm, "A18 image digest mismatch"))
        control, _ = read(RESULTS / arm / f"{graph}.csv")
        require(control["image"] == row["bytes"], path)
        if row["policy"] == "off":
            require(int(row["bytes"]) == meta[-1]["succinct_bytes"], path)
        else:
            require((row["magic"] == "TLSUCC08") == (int(control["band_mask"]) != 0), path)
            for i, measured in enumerate(meta[:4]):
                require(measured == {**meta[0], "mode": i}, path)
                require(measured["envelope"] == int(control["envelope_bytes"]), path)
                require(measured["exact"] == measured["singletons"] == 0, path)
                require(all(measured[k] == int(control[k]) for k in ("image", "band_mask")), path)
    return meta[:5]


def check_guides(path, graph, meta):
    require(meta[4]["dense_pos_allocated"] > 0 and meta[-1]["pos_only_allocated"] > 0, path)
    with (path.parent.parent / f"{graph}.images.csv").open() as stream:
        manifest = list(csv.DictReader(stream))
    require([r["policy"] for r in manifest] == list(GUIDES), path)
    with (RESULTS / "build-a22.csv").open() as stream:
        stable = {r["arm"]: r["sha256"] for r in csv.DictReader(stream) if r["fixture"] == graph}
    with (RESULTS / "bands/phase.csv").open() as stream:
        phase = {r["shift"]: r["image_sha256"] for r in csv.DictReader(stream) if r["graph"] == graph}
    digests = {"Succinct": stable["stable-both"], "Greedy": stable["greedy"],
               "LiftedOne": phase["1"], "LiftedThree": phase["3"]}
    for i, row in enumerate(manifest):
        strategy = row["policy"]
        control, _ = read(RESULTS / GUIDES[strategy] / f"{graph}.csv")
        require(int(row["bytes"]) == int(control["image"]), path)
        require((row["magic"] == "TLSUCC09") == (int(control["replicas"]) != 0), path)
        if strategy in digests:
            require(row["sha256"] == digests[strategy], (path, strategy))
        if i:
            measured = meta[i-1]
            require(measured["mode"] == i-1 and measured["envelope"] == int(control["envelope_bytes"]), path)
            require(all(measured[k] == int(control[k]) for k in ("image", "band_mask", "replicas")), path)
            require(measured["exact"] == measured["singletons"] == 0, path)
        else:
            require(int(control["image"]) == meta[-1]["succinct_bytes"], path)
    published = RESULTS / "frontier/a25-quotient-pos" / f"{graph}.images.csv"
    if published.exists():
        with published.open() as stream:
            require(list(csv.DictReader(stream)) == manifest, (path, "guide manifest"))
    return meta[:5]


def image_policies(study, base):
    if study != QUOTIENT:
        return {arm: band_env(f"a18-{base}-{arm}") for arm in ("off", "optimal")}
    return {
        "Succinct": quotient_env("off"),
        "Greedy": joint_env("off", trace=False) | {"TL_SUCCINCT_LIVE": "1"},
        "PackedOne": quotient_env("1"),
        "LiftedOne": quotient_env("1") | {"TL_SUCCINCT_PHASE": "ef"},
        "LiftedThree": quotient_env("3") | {"TL_SUCCINCT_PHASE": "ef"},
    }


def chain_controls(temp, output, data, exe, builder, study):
    base, axis = study.split("-")[-2:]
    policies = image_policies(study, base)
    panel = "quotient-pos" if study == QUOTIENT else f"chain-{axis}"
    for graph, (n, expected) in DUMPS.items():
        case = data / f"l4-pilot-{graph}"
        require(sha256((case / "rows.bin").read_bytes()).hexdigest() == expected, graph)
        require(sha256((case / "db/dictionary.unified").read_bytes()).hexdigest() == DICTIONARIES[graph], graph)
        shared = dict(RAYON_NUM_THREADS="1", TMPDIR=str(temp))
        images = []
        with (output / f"{graph}.images.csv").open("x") as stream:
            table = csv.writer(stream, lineterminator="\n")
            table.writerow(("policy", "bytes", "magic", "sha256"))
            for policy, options in policies.items():
                path = temp / f"{graph}.{policy}.img"
                env = shared | options
                subprocess.run(["/usr/bin/nice", "-n", "16", builder, f"@{case / 'rows.bin'}", str(n),
                                "512", "build", path], stdout=sys.stderr, check=True, env=env)
                raw = path.read_bytes()
                if study == QUOTIENT and policy in ("PackedOne", "LiftedOne", "LiftedThree"):
                    original = images[0].read_bytes()
                    require(raw[16:len(original) + 8] == original[:-8], (graph, "core changed"))
                table.writerow((policy, len(raw), raw[:8].decode(), sha256(raw).hexdigest()))
                images.append(path)
        for label, q, cycles in (("smoke", "32", "1"), ("full", "512", "2")):
            dest = output / label
            dest.mkdir(exist_ok=True)
            timing = "-l" if platform.system() == "Darwin" else "-v"
            with (dest / f"{graph}.csv").open("xb") as out, (dest / f"{graph}.time").open("xb") as err:
                subprocess.run(["/usr/bin/time", timing, "/usr/bin/nice", "-n", "16", exe,
                                case / "rows.bin", case / "db", q, cycles, panel, *images],
                               env=shared | next(iter(policies.values())), stdout=out, stderr=err, check=True)


def replay(output, data, study):
    output.mkdir(parents=True, exist_ok=False)
    for name, (_, expected) in DUMPS.items():
        case = data / f"l4-pilot-{name}"
        require(sha256((case / "rows.bin").read_bytes()).hexdigest() == expected, name)
        dictionary = case / "db/dictionary.unified"
        require(sha256(dictionary.read_bytes()).hexdigest() == DICTIONARIES[name], dictionary)
    with tempfile.TemporaryDirectory() as temp:
        exe = build(Path(temp), study)
        if study in CHAINS or study == QUOTIENT:
            chain_controls(Path(temp), output, data, exe, Path(temp) / "standalone", study)
            return
        if study in FORWARD:
            forward_controls(Path(temp), output, data, exe, Path(temp) / "standalone", study)
            return
        for name in DUMPS:
            case = data / f"l4-pilot-{name}"
            policies = ("default", "packed") if name == "ontology" else ("packed", "default")
            if study in FRONTIERS:
                policies = ("smoke", "full")
            for policy in policies:
                path = output / policy
                path.mkdir(exist_ok=True)
                timing = "-l" if platform.system() == "Darwin" else "-v"
                env = {"RAYON_NUM_THREADS": "1", "TMPDIR": temp}
                if study.endswith(("-signed", "-priced")):
                    env["TL_SUCCINCT_SLICES"] = study.rsplit("-", 1)[-1]
                    env["TL_SUCCINCT_BUILD"] = "fused"
                if study == "frontier-a9" or study.endswith(("-signed", "-priced")):
                    env["TL_SUCCINCT_SEEK"] = "pair"
                if study == "frontier-a13-priced":
                    env["TL_SUCCINCT_INTERSECT"] = "word"
                if study == "a8-64":
                    env["TL_SUCCINCT_LEAVES"] = "64"
                if study.startswith("a7-"):
                    env["TL_SUCCINCT_LIFT"] = study.split("-")[1]
                if policy == "packed":
                    env.update(TL_PACKED_TAIL="full", TL_PACKED_LAYOUT="adaptive")
                params = ["512", "12"]
                if study in FRONTIERS:
                    params = ["32", "1", "frontier"] if policy == "smoke" else ["512", "2", "frontier"]
                with (path / f"{name}.csv").open("xb") as out, (path / f"{name}.time").open("xb") as err:
                    subprocess.run([
                        "/usr/bin/time", timing, "nice", "-n", "16", exe,
                        case / "rows.bin", case / "db", *params,
                    ], env=env, stdout=out, stderr=err, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", choices=STUDIES, default="a4")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--data", type=Path)
    args = parser.parse_args()
    folder = RESULTS / "reverse" / args.study
    if args.study in FRONTIERS:
        folder = RESULTS / "frontier" / args.study.removeprefix("frontier-")
    if args.output or args.data:
        if not (args.output and args.data):
            parser.error("replay needs both --data and --output")
        replay(args.output, args.data, args.study)
        folder = args.output
    summarize(folder, sys.stdout, args.study)
