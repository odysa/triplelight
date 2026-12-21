"""Price every compact audit rank with the earlier physical panel's separately decoded rows."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from check_pos import input_frames
from pos_oracle import charge, greedy, optimum
from pos_release import SEALS
from pos_stream import CONTROLS, digest, verify
from stream_certificate import SCENARIOS, require


def compare(record, old):
    graph, snapshot = record["graph"], record["snapshot"]
    results = verify(record)
    raw = gzip.decompress((old / (graph + ".jsonl.gz")).read_bytes())
    require(digest(raw) == SEALS[graph], "changed physical control")
    data = list(map(json.loads, raw.splitlines()))
    setup, original = data[:2]
    audit, = [row for row in data if row["kind"] == "audit"]
    frames = input_frames(audit, setup["count"])
    require(original["arm"] == "independent" and audit["predicates"] == results["work"]["predicates"]
            and original["files"]["MANIFEST"]["sha256"] == snapshot["manifest_sha256"]
            and {k: v["bytes"] for k, v in original["files"].items()} == snapshot["files_bytes"],
            "changed source snapshot")
    require(sum(f.donor for f in frames) == results["checked"]["donor"], "donor bytes mismatch")
    counts = Counter()
    for name, (q, call) in SCENARIOS.items():
        chosen = greedy(frames, q, call)
        for arm in ("independent", "ordered", "scatter"):
            expected = charge(frames, set() if arm == "independent" else chosen,
                              arm != "scatter", q, call)
            require(expected == results["costs"][name][arm], "independent pricing mismatch")
            counts["costs"] += 1
            if arm != "independent" and call:
                proof = results["certificates"][name][arm]
                best = optimum(frames, arm == "ordered", q, call)["cost"]["score"]
                require(proof["lower"] <= best <= proof["upper"], "incorrect certificate")
                counts["certified"] += int(proof["lower"] == proof["upper"])
                counts["optimal"] += int(best == proof["upper"])
                counts["prices"] += 1
    details = dict(rss=record["run"]["peak_rss_bytes"], peak=results["placement"]["partial_peak"],
                   references=results["checked"]["references"],
                   options={k: v["ordered"]["optional"] for k, v in results["certificates"].items()},
                   ordered_gaps={k: v["ordered"]["read_gap"] for k, v in results["certificates"].items()})
    return counts, details


def check(directory):
    old = Path(__file__).resolve().parents[2] / "results/vldb-pos-order-v1"
    totals, cohorts, detail = Counter(), set(), {}
    for graph in CONTROLS:
        record = json.loads((directory / (graph + ".json")).read_bytes())
        require(record["graph"] == graph, "wrong graph")
        cohorts.add((record["binary_sha256"], tuple(sorted(record["host"].items()))))
        counts, detail[graph] = compare(record, old)
        totals.update(counts)
    require(len(cohorts) == 1, "changed host or binary")
    return dict(totals=totals, graphs=detail)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(check(args.directory), indent=2))
