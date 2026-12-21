#!/usr/bin/env python3
"""Verify ordered answer digests, oracle counts and process-wide physical payload deltas."""
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from check_donor import require, work
from donor_prefixes import CACHE, FIELDS, VERSION, config, sessions
from donor_oracle import compare

EMPTY = sha256(b"").hexdigest()
ACCESS = ("references", "shared_frames", "donor_retries", "donor_bytes", "donor_rows",
          "donor_decoded_rows")
ARMS = {"A": "adaptive-words", "AS": "combined-words",
        "AS-carry": "combined-words-carry", "AS-run": "combined-words-run"}


def oracle(predicted, arm):
    if arm == "A":
        return Counter()
    p = Counter(predicted)
    expected = Counter({"access."+key: p[key] for key in ACCESS})
    if arm in ("AS-carry", "AS-run"):
        expected.update({"reuse.donors": p["lane"], "reuse.bytes": p["saved"],
                         "reuse.rows": 256*p["lane"]})
        expected["access.donor_bytes"] -= p["saved"]
        expected["access.donor_rows"] -= 256*p["lane"]
    if arm == "AS-run":
        expected.update({"run.calls": p["grouped"], "run.extra_bytes": p["raw"]})
        expected["access.donor_bytes"] -= p["raw"]
    return expected


def validate(row, case, mode, arm):
    require(row["status"] == "ok" and row["rows"] == case["rows"], "probe mismatch")
    require(row["body_sha256"] == (EMPTY if mode == "count" else case["sha256"])
            and row["bytes"] == (0 if mode == "count" else row["rows"]*8), "wrong ID sequence")
    stats = Counter({k: row[k] for k in FIELDS + ["wall_ns"]})
    require(all(v >= 0 for v in stats.values()) and row["wall_ns"] >= row["execution_ns"] > 0,
            "invalid clocks or negative counters")
    require(row["all_calls"] == row["pos_calls"] + row["osp_calls"] and
            row["all_bytes"] == row["pos_bytes"] + row["osp_bytes"], "unexpected index traffic")
    stats["outside_ns"] = stats["wall_ns"] - stats["execution_ns"]
    if mode == "cursor":
        require(not row["events"], "cursor used a packed kernel")
        return stats
    measured = work(row["events"], ARMS[arm], False)
    require(measured["unary.calls"] == 1 and measured["unary.rows"] == case["rows"]
            and measured["access.matched_rows"] == case["rows"] and row["polls"] > 0,
            "no completed unary projection")
    expected = oracle(case["predicted"], arm)
    keys = set(expected) | {"access."+key for key in ACCESS}
    keys.update(k for k in measured if k.startswith(("run.", "reuse.")))
    for key in keys:
        require(measured[key] == expected[key], f"donor model mismatch for {key}")
    stats.update(measured)
    stats["edge_bytes"] = row["osp_bytes"] - expected["access.donor_bytes"]
    stats["edge_calls"] = (row["osp_calls"] - expected["access.references"]
                           - expected["access.donor_retries"] + expected["run.calls"])
    require(stats["edge_bytes"] >= 0 and stats["edge_calls"] >= 0 and
            stats["pos_bytes"] >= stats["access.payload_bytes"], "physical traffic below payload")
    return stats


def verify(source):
    rows = iter(source)
    setup = next(rows)
    require(setup["kind"] == "setup" and setup["version"] == VERSION and setup["cache_mb"] == CACHE,
            "wrong prefix campaign")
    compare(setup["files"]["A"], setup["files"]["AS"])
    require(setup["controls"] == {f"{m}/{n}": config(m, n) for m, n in sessions()}, "wrong policy")
    require(re.fullmatch("[0-9a-f]{40}", setup["revision"]) and
            re.fullmatch("[0-9a-f]{64}", setup["binary_sha256"]), "missing release")
    cases = setup["cases"]
    require(cases and sum(c["rows"] for c in cases) <= setup["triples"], "wrong key set")
    top = set(sorted(range(len(cases)), key=lambda i: -cases[i]["rows"])[:3])
    totals, keys, paired = defaultdict(Counter), Counter(), {}
    predicted = Counter()
    for case in cases:
        predicted.update(case["predicted"])
    for mode, arm in sessions():
        for cycle in (0, 1):
            for i, case in enumerate(cases):
                row = next(rows)
                tag = (mode, arm, cycle, i)
                require((row["mode"], row["arm"], row["cycle"], row["key"]) == tag and
                        row["kind"] == "probe", "incomplete or reordered session")
                try:
                    stats = validate(row, case, mode, arm)
                except ValueError as err:
                    raise ValueError(f"{tag} {err}") from err
                bucket = "direct" if case["predicted"].get("shared_frames") else "mixed"
                for group in ("all", bucket, *(["top3"] if i in top else [])):
                    name = f"{mode}/{arm}/{cycle}/{group}"
                    totals[name].update(stats)
                    keys[name] += 1
                # The same serial sequence must incur the same uncached
                # boundary and POS traffic. Capture each key, not just sums.
                if arm != "A" and mode != "cursor":
                    basis = tuple(stats[k] for k in ("edge_calls", "edge_bytes", "pos_calls",
                                                      "pos_bytes", "polls", "access.frame_rows"))
                    require(paired.setdefault((mode, cycle, i), basis) == basis,
                            f"physical non-donor work changed at {tag}")
    require(next(rows) == {"kind": "complete", "failures": 0} and next(rows, None) is None,
            "missing completion")
    return dict(queries=len(cases)*2*len(list(sessions())), revision=setup["revision"],
                geometry=setup["geometry"], prefix_model=predicted, samples=keys, totals=totals,
                files={k: sum(v["size"] for v in files.values())
                       for k, files in setup["files"].items()})


if __name__ == "__main__":
    with gzip.open(Path(sys.argv[1]), "rt") as source:
        print(json.dumps(verify(map(json.loads, source)), indent=2, sort_keys=True))
