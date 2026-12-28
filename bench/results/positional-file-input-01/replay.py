"""Recompute the recorded panel. Timings are descriptive, in scheduled order."""
import csv
import gzip
import hashlib
import json
import re
import statistics
import sys
from collections import Counter
from decimal import Decimal, getcontext
from pathlib import Path


HERE = Path(__file__).resolve().parent
getcontext().prec = 55
ROWS = 9_207_080
REFERENCE = "08318fc5195f6b73573dcc528294ac9937531137aa642cda453ccbc23500af1a"
SOURCE = "f3459878d3f887ceb86927ad48e75ab3cdffd3525f9196cc1c9ff91872a822f9"
FILES = {"MANIFEST", "dictionary.unified", "spo", "pos", "pso", "osp"}


def need(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def pin(v):
    return isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v)


def commitment(row):
    # Reconstruct the collector's record.json including its final newline.
    body = {k: value for k, value in row.items() if k != "artifacts"}
    text = json.dumps(body, indent=1, sort_keys=True, allow_nan=False) + "\n"
    return sha(text.encode("ascii"))


def number(v):
    return type(v) is int and 0 <= v < 2**63


def record(row, samples):
    sid = row["sequence"]
    if row["status"] == "unissued":
        need(not samples and set(row) == set("sequence workers block arm status".split()), "skip")
        return False
    need(all(number(row[k]) for k in ("wall_ns", "samples", "workspace_B", "non_image_B",
                                     "allocated_B")), "negative counter")
    need(0 < row["wall_ns"] and len(samples) == row["samples"], "sample count")
    for j, sample in enumerate(samples):
        ns, logical, other, _ = sample
        need(all(number(n) for n in sample) and logical >= other, "sample")
        need(j == 0 or ns >= samples[j - 1][0], "sample order")
    for j, key in enumerate(("workspace_B", "non_image_B", "allocated_B"), 1):
        need(row[key] == max((item[j] for item in samples), default=0), key)
    parts = row["files"]
    need(set(parts) <= FILES, "unregistered output file")
    for size, checksum in parts.values():
        need(number(size) and pin(checksum), "file record")
    names = "".join(f"{parts[k][1]}  base/{k}\n" for k in sorted(parts))
    hashes = row["artifacts"]
    need(set(hashes) == {"record.json", "hashes", "build.err", "build.log", "samples.tsv"}
         | ({"verification"} if row["verify_exit"] is not None else set()), "trace fields")
    need(all(map(pin, hashes.values())) and sha(names.encode()) == hashes["hashes"], "file list")
    exact = hashes["hashes"] == REFERENCE
    need(row["source_match"] is exact and (not exact or set(parts) == FILES), "file match")
    need(type(row["verified"]) is bool and type(row["exit"]) is int, "exit type")
    need(type(row["stops"]) is list and set(row["stops"]) <= {"timeout", "disk_reserve"}, "stop")
    need((row["verify_exit"] is None) == (bool(row["stops"]) or "MANIFEST" not in parts)
         and (row["verify_exit"] is None or type(row["verify_exit"]) is int), "verify exit")
    clocks = row["process_seconds"]
    need(clocks is None or (type(clocks) is list and len(clocks) == 3 and
         all(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value) for value in clocks)), "process clocks")
    need(not row["verified"] or row["verify_exit"] == 0, "verification")
    need(row["rss_B"] is None or number(row["rss_B"]), "rss")
    if row["stops"]:
        expected = "stopped"
    elif row["exit"] != 0:
        expected = "build_error"
    elif not row["verified"]:
        expected = "verification_failed"
    elif not exact:
        expected = "verified_different"
    elif not row["rss_B"] or not samples or not row["process_seconds"]:
        expected = "missing_resources"
    else:
        # Directory contents are knowable only in the original run.
        need(row["status"] in ("match", "unexpected_files"), "unknown result")
        expected = row["status"]
    need(row["status"] == expected, f"incorrect disposition {sid}")
    need(hashes["record.json"] == commitment(row), "collector record")
    return expected == "match" and row["wall_ns"] <= 180_000_000_000


def matrix(rows, observations):
    need(len(rows) == 48, "all 48 positions are required")
    teams = [(2, 1, 4), (4, 2, 1), (1, 4, 2), (2, 4, 1)]
    need(len(observations) == 48, "sample panel")
    cells, valid = {}, {}
    stopped = False
    for seq, row in enumerate(rows):
        need(not stopped or row["status"] == "unissued", "issued after stop")
        stopped = stopped or bool(row.get("stops"))
        block, local = divmod(seq, 12)
        workers = teams[block][local // 4]
        arm = "ABDCBCADCDBADACB"[4 * block + local % 4]
        need(all(number(row[k]) for k in ("sequence", "workers", "block")), "sequence counters")
        need(row["sequence"] == seq and row["workers"] == workers and row["block"] == block
             and row["arm"] == arm, "position")
        valid[seq] = record(row, observations[seq])
        cells.setdefault((workers, arm), []).append(row)
    return cells, valid


def inputs(data):
    meta = json.loads((data / "registration.json").read_bytes())
    need(meta["rows"] == ROWS and meta["deadline_s"] == 180 and meta["sampling_s"] == 0.025,
         "workload")
    need(meta["collector"] == sha((HERE / "acquire.py").read_bytes()), "collector")
    need(pin(meta["input_seal"]) and pin(meta["plan"]), "input commitments")
    need(sha((HERE / "reference.sha256").read_bytes()) == REFERENCE, "reference list")
    assets = meta["assets"]
    need(assets["input"] == [1256488391, SOURCE] and assets["gold"][1] == REFERENCE, "anchors")
    need(set(assets) == {"old", "new", "input", "gold"} and assets["old"][1] != assets["new"][1]
         and all(number(n) and pin(h) for n, h in assets.values()), "identities")
    observations = [[] for _ in range(48)]
    with gzip.open(data / "samples.tsv.gz", "rt", encoding="ascii", newline="") as f:
        r = csv.reader(f, delimiter="\t")
        need(next(r) == "sequence relative_ns logical_B other_B allocated_B".split(), "columns")
        prior = 0
        for line in r:
            seq, *sample = map(int, line)
            need(prior <= seq < 48 and len(sample) == 4, "sample index")
            observations[seq].append(sample)
            prior = seq
    return json.loads((data / "jobs.json").read_bytes()), observations


def mean(ratios):
    return (sum(r.ln() for r in ratios) / len(ratios)).exp()


def analyze(data):
    return aggregate(*inputs(data))


def aggregate(rows, observed):
    cells, eligible = matrix(rows, observed)
    sizes = {tuple(sorted((key, record[0]) for key, record in r["files"].items()))
             for r in rows if eligible[r["sequence"]]}
    need(len(sizes) <= 1, "inconsistent image sizes")
    total = sum(dict(next(iter(sizes))).values()) if sizes else None
    result = {"status": dict(Counter(r["status"] for r in rows)), "verified": sum(eligible.values()),
              "image_bytes": total, "bytes_per_triple": f"{Decimal(total)/ROWS:.12f}" if total else None,
              "cells": {}, "comparisons": {}}
    for (workers, arm), trials in cells.items():
        key = f"{workers}{arm}"
        blockers = [r["sequence"] for r in trials if not eligible[r["sequence"]]]
        cell = {"blockers": blockers, "qualified": 4 - len(blockers)}
        if not blockers:
            ns = [r["wall_ns"] for r in trials]
            cell.update(median_wall_ns=statistics.median(ns),
                        triples_per_s=f"{Decimal(4*ROWS*10**9)/sum(ns):.6f}",
                        peak_rss=max(r["rss_B"] for r in trials),
                        peak_workspace=max(r["workspace_B"] for r in trials),
                        peak_other=max(r["non_image_B"] for r in trials),
                        peak_allocated=max(r["allocated_B"] for r in trials))
        result["cells"][key] = cell
    for w in (1, 2, 4):
        for a, b in ("BA", "CB", "CD"):
            pairs = list(zip(cells[w, a], cells[w, b], strict=True))
            blockers = sorted(row["sequence"] for pair in pairs for row in pair if not eligible[row["sequence"]])
            view = {"blockers": blockers, "blocks": [None] * len(pairs)}
            if not blockers:
                ratios = [Decimal(x["wall_ns"]) / y["wall_ns"] for x, y in pairs]
                view.update(blocks=[f"{v:.12f}" for v in ratios],
                            geomean=f"{mean(ratios):.12f}", maximum=f"{max(ratios):.12f}",
                            regressions=[i for i, v in enumerate(ratios) if v > 1],
                            omit=[f"{mean(ratios[:i]+ratios[i+1:]):.12f}" for i in range(4)])
            result["comparisons"][f"{w}{a}/{b}"] = view
    return result


def main(arguments):
    if len(arguments) > 1:
        raise SystemExit("usage: replay.py [directory]")
    location = Path(arguments[0]) if arguments else HERE / "records"
    print(json.dumps(analyze(location), sort_keys=True, indent=2))


if __name__ == "__main__":
    main(sys.argv[1:])
