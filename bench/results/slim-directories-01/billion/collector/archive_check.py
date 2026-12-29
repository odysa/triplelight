#!/usr/bin/env python3
"""Validate the public pins and replay the earlier attempt's sampled disk maximum."""

import argparse
import gzip
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import slimhdt as sl  # noqa: E402
import recover as ref  # noqa: E402


def audit(repo):
    old = Path("bench/results/vldb-wave48/import.json")
    ledger = Path("bench/vldb/wdbench/variant.json")
    layout = Path("bench/vldb/hdt_layout.py")
    prior = Path("bench/results/hdt-mirror-v1/attempt-01")
    failure = prior / "failure.json"
    receipt = prior / "receipt.json"
    samples = prior / "build.jsonl.gz"
    logs = prior / "build.log"
    pins = {
        str(name): ref.digest(repo / name)
        for name in (old, ledger, layout, failure, receipt, samples, logs)
    }
    historic = json.loads((repo / old).read_bytes())
    variant = json.loads((repo / ledger).read_bytes())
    check = ref.check
    check(
        historic["source_sha256"] == variant["hdt_sha256"] == sl.HDT_SHA, "source hash"
    )
    check(historic["source_bytes"] == sl.HDT_BYTES, "source bytes")
    check(
        historic["mapping_sha256"] == pins[str(ledger)] == sl.MAPPING_SHA,
        "variant digest",
    )
    check(historic["graph"] == variant["variant"] == sl.GRAPH, "variant")
    check(historic["triples"] == variant["expected_triples"] == ref.ROWS, "triples")
    check(
        sum(
            historic[key]
            for key in ("shared", "subjects_only", "predicates", "objects_only")
        )
        == sl.TERMS,
        "source terms",
    )
    check(
        historic["files_bytes"] == ref.SIZES
        and historic["manifest_sha256"] == ref.PINS["MANIFEST"],
        "stock sizes or manifest",
    )
    text = (repo / layout).read_text()
    check(all(pin in text for pin in ref.PINS.values()), "missing recovery pin")
    stale = json.loads((repo / failure).read_bytes())[0]
    raw = json.loads((repo / receipt).read_bytes())
    check(
        raw["source_sha256"] == sl.HDT_SHA and raw["variant_sha256"] == sl.MAPPING_SHA,
        "old graph",
    )
    check(
        raw["workers"] == 1 and raw["build_env"]["RAYON_NUM_THREADS"] == "4",
        "worker counts",
    )
    check(
        not raw["complete"]
        and raw["build"]["status"] == 0
        and "missing build process IO" in stale["error"],
        "old failure status",
    )
    check(
        pins[str(samples)] == raw["build"]["samples_sha256"]
        and pins[str(logs)] == raw["build"]["log_sha256"],
        "attempt inputs",
    )
    check(
        tuple((repo / logs).read_bytes().splitlines()) == sl.NOTICES, "import notices"
    )
    check(
        raw["sampling_columns"][:6]
        == ["elapsed_ns", "published", "scratch", "unlinked", "all", "free"],
        "old columns",
    )
    count = peak = temporary = pre_output = last = 0
    with gzip.open(repo / samples, "rb") as rows:
        for line in rows:
            ns, output, scratch, unlinked, total, free, *_ = json.loads(line)
            check(
                total == output + scratch + unlinked and ns > last,
                "old sample accounting",
            )
            count += 1
            peak = max(peak, total)
            temporary = max(temporary, scratch + unlinked)
            if output == 0:
                pre_output = max(pre_output, total)
            last = ns
    estimate = sl.estimate(76 * sl.GIB)
    prior_estimate = estimate["historical_attempt"]
    check(
        peak == stale["build"]["total"] == prior_estimate["total_allocated_B"],
        "old peak",
    )
    check(
        temporary
        == stale["build"]["temporary"]
        == prior_estimate["temporary_allocated_B"],
        "old scratch",
    )
    check(count == raw["build"]["samples"], "old samples")
    return dict(
        files=pins,
        source=sl.GRAPH,
        prior_import_rc=0,
        prior_receipt_complete=False,
        prior_failure=stale["error"],
        prior_samples=count,
        peak_allocated_B=peak,
        peak_before_visible_output_B=pre_output,
        peak_temporary_B=temporary,
        model_minus_observed_B=estimate["estimated_build_B"] - peak,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    print(sl.encode(audit(parser.parse_args().repo)), end="")
