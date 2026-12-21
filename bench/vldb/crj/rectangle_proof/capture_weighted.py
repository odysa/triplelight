"""Run an already compiled weighted query test against isolated synthetic inputs."""
import argparse
from itertools import product
import json
import os
from pathlib import Path
import subprocess


FIXTURES = ("example", "three-two", "two-three", "overlap")
ORDERS = ("row", "column")
MODES = ("cover", "cover-reverse")


def _compile(profile, library, output):
    # Cargo supports both a single dependency directory and split build outputs.
    dirs = {profile / "deps", *profile.glob("build/*/*/out")}
    tool = Path(__file__).with_name("fixture_ids.rs")
    command = ["rustc", "+1.100.0", "--edition", "2024", tool, "--extern",
               f"triplelight={library}", "-o", output]
    for path in sorted(dirs):
        if path.is_dir():
            command.extend(("-L", f"dependency={path}"))
    subprocess.run(command, check=True)


def _fixtures(root, factor):
    graph = (root / "docs/vldb/example/graph.nt").read_bytes()
    test = (root / "tests/query/paths/weighted.rs").read_bytes()
    overlap = test.split(b'const OVERLAP: &[u8] = br#"', 1)[1].split(b'"#;', 1)[0]
    yield graph
    yield graph + b"\n<urn:s3> <urn:b> <urn:B> .\n"
    yield graph + b"\n<urn:t3> <urn:d> <urn:D> .\n<urn:t3> <urn:right> <urn:r1> .\n"
    yield overlap
    if factor != "cells":
        base = graph.split(b"<urn:s1> <urn:edge>")[0] + b"<urn:s3> <urn:b> <urn:B> .\n"
        hub = [*(f"<urn:s{s}> <urn:edge> <urn:h> ." for s in range(1, 4)),
               *(f"<urn:h> <urn:edge> <urn:t{t}> ." for t in range(1, 3))]
        yield base + ("\n".join(hub) + "\n").encode()


def _export(binary, data):
    dictionary = {}
    terms = []
    raw = subprocess.check_output([binary], input=data)
    for line in raw.decode().splitlines():
        key, value = line.split("\t", 1)
        if dictionary.setdefault(key, value) != value:
            raise ValueError("multiple terms at one ID")
        terms.append(int(key))
    if len(terms) % 3:
        raise ValueError("partial triple in ID export")
    return dict(dictionary=dictionary, triples=[terms[i:i + 3] for i in range(0, len(terms), 3)])


def capture(root, output, worker, profile, library, factor):
    output.mkdir(mode=0o700)
    dump = output / "fixture-ids"
    _compile(profile, library, dump)
    names = FIXTURES if factor == "cells" else (*FIXTURES, "hub")
    for name, data in zip(names, _fixtures(root, factor), strict=True):
        (output / (name + ".all.json")).write_text(json.dumps(_export(dump, data)) + "\n")
    test = "paths::weighted::weighted_reachability_counts_preserve_rdf_bags_and_dispatch"
    files = dict(REPR_LOG="jsonl", CRJ_LOG="dispatch", CRJ_TRACE="trace",
                 CRJ_FACTOR_LOG="stats", CRJ_TRACE_FACTORS="factors")
    modes = MODES if factor == "cells" else ("meeting",)
    for sweep, mode in product(ORDERS, modes):
        env = {k: v for k, v in os.environ.items() if not k.startswith("TL_")}
        env.update(TL_TEST_WEIGHTED_PATH=sweep, TL_CRJ=mode, TL_CRJ_FACTOR=factor, TL_CRJ_SWEEP=sweep)
        for key, suffix in files.items():
            env["TL_" + key] = str(output / f"{mode}-{sweep}.{suffix}")
        subprocess.run([worker, "--exact", test, "--nocapture"], env=env, cwd=root, check=True)
        if any(not (output / f"{mode}-{sweep}.{suffix}").is_file() for suffix in files.values()):
            raise ValueError("missing active test output")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--worker", type=Path, required=True)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--library", type=Path, required=True)
    choices = ("cells", "contact", "contact-live", "contact-groups", "contact-retire",
               "contact-frontier", "contact-pivot", "contact-double", "contact-prefix",
               "contact-universal", "contact-dense", "contact-runs", "contact-bits",
               "contact-cache", "contact-branch", "contact-fold", "contact-switch",
               "contact-reset", "contact-fill", "contact-deficit", "contact-discount",
               "contact-forecast", "contact-rent", "contact-paid", "contact-full",
               "contact-replay", "contact-restore", "contact-sorted", "contact-window",
               "contact-compact", "contact-recover")
    parser.add_argument("--factor", choices=choices, default="cells")
    args = parser.parse_args()
    capture(args.root.resolve(), args.output.resolve(), args.worker.resolve(),
            args.profile.resolve(), args.library.resolve(), args.factor)
