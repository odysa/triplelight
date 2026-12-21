"""Isolate repeated-subtree sharing and all-depth lower bounds in the closure builder."""

import argparse
import csv
from hashlib import sha256
from pathlib import Path
from statistics import median
import subprocess
import tempfile

from build_panel import process, timing
from closure_check import check
from evidence import DUMPS, RESULTS, SYNTHETIC, require
from forest_score import COSTS, TIMES
from object_score import source

TRACE = ("columns", "grants", "events", "depths", "proofs", "flows", "h", "selected", "price")
FIELDS = ("fixture", "toll", "slot", "mode", "n", *TRACE, "stored", "moved", *COSTS, "sha256",
          *TIMES, "real_s", "user_s", "sys_s", "rss_bytes")
MODES = ("off", "share", "bound", "both")
SCHEDULE = (*MODES, *reversed(MODES))


def jobs():
    for graph in DUMPS:
        for toll in (0, 64, 512):
            yield graph, toll
    for graph in SYNTHETIC:
        yield graph, 0


def run(builder, name, n, output, toll, mode, *, forest=False):
    env = dict(LC_ALL="C", TL_SUCCINCT_BUILD="fused", TL_SUCCINCT_AXIS=f"closure-{toll}",
               TL_SUCCINCT_TRACE_CHOICE="1", TL_SUCCINCT_CUT=mode)
    if forest:
        env["TL_SUCCINCT_FOREST"] = "auto"
    cmd = ["/usr/bin/time", *timing(), "/usr/bin/nice", "-n", "16",
           builder, name, str(n), "1", "build", output]
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env)
    require(proc.returncode == 0, (proc.returncode, proc.stdout, proc.stderr))
    meta = dict(x.split("=") for x in proc.stdout.splitlines()[1].split()[1:])
    trace = [line for line in proc.stderr.splitlines() if line.startswith("cut ")]
    require(len(trace) <= 1, trace)
    counts = (dict(x.split("=") for x in trace[0].split()[1:])
              if trace else dict.fromkeys(TRACE, 0))
    require(tuple(counts) == TRACE, counts)
    blob = output.read_bytes()
    require(int(meta["image"]) == len(blob), name)
    info = check(blob, None)
    return (*counts.values(), info[4], info[6], *[meta[k] for k in COSTS], sha256(blob).hexdigest(),
            *[meta[k] for k in TIMES], *process(proc.stderr))


def record(data, builder, output):
    with tempfile.TemporaryDirectory() as temp, output.open("x") as fp:
        writer = csv.writer(fp, lineterminator="\n")
        writer.writerow(FIELDS)
        image = Path(temp) / "selected"
        for graph, toll in jobs():
            name, n = source(graph, data)
            for slot, mode in enumerate(SCHEDULE):
                result = run(builder, name, n, image, toll, mode)
                writer.writerow((graph, toll, slot, mode, n, *result))
                fp.flush()
                image.unlink()
            print("recorded", graph, toll, flush=True)


def audit(path):
    with (RESULTS / "closure-a49" / "costs.csv").open() as fp:
        pilot = {(r["fixture"], r["mode"]): r for r in csv.DictReader(fp)}
    with path.open() as fp:
        rows = csv.DictReader(fp)
        require(tuple(rows.fieldnames) == FIELDS, path)
        for graph, toll in jobs():
            timings = {mode: [] for mode in MODES}
            reference = {}
            for slot, mode in enumerate(SCHEDULE):
                row = next(rows)
                require((row["fixture"], int(row["toll"]), int(row["slot"]), row["mode"]) ==
                        (graph, toll, slot, mode), row)
                require(int(row["n"]) == (DUMPS[graph][0] if graph in DUMPS else 1_000_000), row)
                require(all(int(row[k]) > 0 for k in (*TIMES, "rss_bytes")), row)
                require(int(row["image"]) == sum(int(row[k]) for k in COSTS[1:]), row)
                require(int(row["replicas"]) == 0 and len(bytes.fromhex(row["sha256"])) == 32, row)
                require(int(row["grants"]) <= int(row["events"]), row)
                require(int(row["selected"]) >= int(row["stored"]), row)
                require(int(row["proofs"]) + int(row["flows"]) <= int(row["depths"]), row)
                if mode in ("off", "share"):
                    require(row["proofs"] == "0" and row["flows"] == row["depths"], row)
                if mode in ("off", "bound"):
                    require(row["grants"] == row["events"], row)
                if graph in DUMPS:
                    key = f"closure-{toll}" if toll else "closure"
                    require(pilot[graph, key]["sha256"] == row["sha256"], row)
                if not reference:
                    reference = row
                for k in (*COSTS, "sha256", "columns", "events", "depths", "h", "selected",
                          "price", "stored", "moved"):
                    require(reference[k] == row[k], (k, row))
                timings[mode].append(int(row["build_ns"]))
            print(graph, toll, {m: round(median(s)/1e6, 2) for m, s in timings.items()})
        require(next(rows, None) is None, "extra build")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("data", "builder", "output"):
        parser.add_argument("--" + flag, type=Path)
    args = parser.parse_args()
    if any(vars(args).values()):
        if not all(vars(args).values()):
            parser.error("replay requires data, builder and output")
        record(args.data, args.builder, args.output)
    audit(args.output or RESULTS / "cut-a50.csv")
