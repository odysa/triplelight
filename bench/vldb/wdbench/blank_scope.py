"""Register the fixed isolated-blank diagnostic from independent length evidence."""

import argparse
import csv
import io
import inspect
from pathlib import Path
import sys

from docs.vldb.cardinality import java, volume_io
from audit_pack import LIMITS, encoded, fingerprint, parse, require, uint
from factor_scope import MANIFEST, pinned
from prepare import digest, manifest
import run


CONTROLS = ("single_bgps/29", "single_bgps/19", "c2rpqs/429")
OPEN = "paths/143"
DRIVERS = ("HdtIndex", "HdtReference", "HdtVariant")
SOURCES = [java.HARNESS / "jena" / (name + ".java") for name in DRIVERS]


def register(source):
    schedule = manifest(pinned(source), "full")
    checksums = {}

    def read(path):
        data = path.read_bytes()
        checksums[str(path.relative_to(java.BENCH.parent))] = digest(data)
        return data

    wave = java.RESULTS / "vldb-wave75"
    prior = parse(read(wave / "derived.json"))["modes"]["jena"]["outcomes"]
    sizes = parse(read(wave / "derived-counts.json"))["modes"]["jena"]["series"]["row_counts"]
    require(list(prior) == list(schedule["query_sha256"]), "unexpected Jena schedule")
    controls = {k: prior[k] for k in CONTROLS}
    require(all(fingerprint(v) for v in controls.values()), "incomplete controls")
    targets = {k: dict(rows=n, witness="jena_blank") for (k, outcome), n in zip(prior.items(), sizes, strict=True)
               if outcome == "unsupported_bnode"}
    require(len(targets) == 28, "changed mapped Jena cohort")

    raw = read(java.BENCH.parent / "docs/vldb/wd-funnel/intents.tsv")
    records = csv.DictReader(io.StringIO(raw.decode()), delimiter="\t")
    arms = records.fieldnames[5:]
    require(len(arms) == 10, "missing historical schedules")
    declined = {r["case"] for r in records if all(r[k] == "unsupported/unsupported_bnode" for k in arms)}
    require(len(declined) == 44 and targets.keys() <= declined, "changed historical blank rejections")
    remaining = declined - targets.keys()

    # One independent traversal witnessed blank nodes even though the ordinary workers hit memory limits.
    answer = parse(read(java.RESULTS / "crj-open/independent-700k.json"))["answers"][OPEN]
    require(OPEN not in declined and answer["bag"]["blank_nodes"] == 99, "unexpected open-path witness")
    targets[OPEN] = dict(rows=answer["rows"], witness="hdt_open", variables=answer["variables"], bag=answer["bag"])

    panel = parse(read(volume_io.EVIDENCE / "registration.json"))
    require(panel["manifest"] == MANIFEST, "changed path panel")
    _, attempts = volume_io.decode(read(volume_io.EVIDENCE / "paths.out"), panel["roster"], panel["syntax"])
    for row in attempts:
        k = row["key"]
        if k in remaining and row["status"] == "count":
            require(k.startswith("c2rpqs/") and k not in targets, "duplicate or unexpected path")
            targets[k] = dict(rows=row["rows"], witness="hdt_path_count", phase=row["phase"])
    outside = sorted(remaining - targets.keys())
    require(outside == ["c2rpqs/504", "c2rpqs/507"], "changed no-count cases")
    require(len(targets) == 43 and all(uint(v["rows"], 1) and v["rows"] <= LIMITS["max_rows"]
                                       for v in targets.values()), "out-of-scope answer length")
    require(sum(v["rows"] for v in targets.values()) == 899_924, "changed aggregate answer length")
    require(controls.keys().isdisjoint(targets), "control also counted as a target")

    graph, _ = java.dependencies()
    for path in [*SOURCES, java.BENCH / "vldb/crj/reference/open/open_check.py"]:
        read(path)
    # Pin the actual comparators, independently of unrelated worker CLI and scheduling changes.
    for function in (run.unique_object, run.rename_isolated, run.check_body, run.canonical):
        checksums[function.__module__ + "." + function.__name__] = digest(inspect.getsource(function).encode())
    order = [*controls, *targets]
    return dict(format="wdbench-blank-plan-v1", graph=graph, dependency_sha256=java.PIN,
                manifest_sha256=MANIFEST, inputs_sha256=checksums, blank_node_check=run.ISOLATED_BNODES,
                limits=LIMITS, order=order, query_sha256={k: schedule["query_sha256"][k] for k in order},
                controls=controls, targets=targets, excluded_missing_count=outside)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    sys.stdout.buffer.write(encoded(register(cli.parse_args().source)))
