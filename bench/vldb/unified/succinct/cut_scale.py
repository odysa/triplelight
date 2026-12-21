"""Charge a large build, check every source membership and compare a complete POS sort."""

import argparse
import csv
from pathlib import Path
import subprocess
import tempfile

from build_panel import process, timing
from cut_panel import FIELDS as BUILD, run
from evidence import RESULTS, require
from object_score import source

FIELDS = (*BUILD, "membership_ns", "membership_reads", "pos_ns", "pos_reads", "rows",
          "proof_real_s", "proof_user_s", "proof_sys_s", "proof_rss_bytes")
JOBS = (("skew", 0), ("split", 512), ("split", 2048))


def verify(builder, name, n, image):
    command = ["/usr/bin/time", *timing(), "/usr/bin/nice", "-n", "16",
               builder, name, str(n), "1", "verify-pos", image]
    result = subprocess.run(command, capture_output=True, text=True, env=dict(LC_ALL="C"))
    require(result.returncode == 0, (result.returncode, result.stdout, result.stderr))
    info = {}
    for line in result.stdout.splitlines()[1:]:
        op, *metrics = line.split()
        info[op] = dict(x.split("=") for x in metrics)
    a, b = info["membership"], info["ordered_pos"]
    require(int(a["n"]) == int(b["n"]) == int(b["decoded"]) == n, info)
    require(a["decoded"] == b["sorted"] == b["buffered"] == "0", info)
    return a["ns"], a["read_bytes"], b["ns"], b["read_bytes"], n, *process(result.stderr)


def record(data, builder, output):
    with tempfile.TemporaryDirectory() as temp, output.open("x") as fp:
        writer = csv.writer(fp, lineterminator="\n")
        writer.writerow(FIELDS)
        image = Path(temp) / "candidate"
        for graph, toll in JOBS:
            name, n = source(graph, data)
            build = run(builder, name, n, image, toll, "both", forest=(graph == "split"))
            print("built", graph, toll, build, flush=True)
            proof = verify(builder, name, n, image)
            print("verified", graph, toll, proof, flush=True)
            writer.writerow((graph, toll, 0, "both", n, *build, *proof))
            fp.flush()
            image.unlink()


def audit(path):
    with (RESULTS / "ternary-a47" / "costs.csv").open() as fp:
        baseline = {(r["fixture"], r["mode"]): r for r in csv.DictReader(fp)}
    with path.open() as fp:
        rows = csv.DictReader(fp)
        require(tuple(rows.fieldnames) == FIELDS, path)
        for graph, toll in JOBS:
            r = next(rows)
            base = baseline[graph, "joint" if graph == "split" else "ternary-price"]
            require((r["fixture"], int(r["toll"]), r["mode"]) == (graph, toll, "both"), r)
            require(base["n"] == r["n"] == r["rows"] and r["replicas"] == "0", r)
            require(int(r["image"]) == sum(int(r[k]) for k in ("payload", "navigation", "framing")), r)
            require(len(bytes.fromhex(r["sha256"])) == 32, r)
            for k in ("build_ns", "write_ns", "open_ns", "rss_bytes", "membership_ns",
                      "membership_reads", "pos_ns", "pos_reads", "proof_rss_bytes"):
                require(int(r[k]) > 0, (k, r))
            if r["stored"] == "0":
                require(r["sha256"] == base["sha256"], r)
            else:
                require(r["stored"] == r["selected"] and int(r["moved"]) > 0, r)
                require(int(r["image"]) + toll*int(r["stored"]) < int(base["image"]), r)
            print(graph, toll, int(r["image"]), int(r["rows"]))
        require(next(rows, None) is None, "extra jobs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("data", "builder", "output"):
        parser.add_argument("--" + flag, type=Path)
    args = parser.parse_args()
    if any(vars(args).values()):
        if not all(vars(args).values()):
            parser.error("replay requires data, builder and output")
        record(args.data, args.builder, args.output)
    audit(args.output or RESULTS / "cut-scale-a50.csv")
