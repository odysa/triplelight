#!/usr/bin/env python3
"""Validate raw signatures and timings before comparing a single mode on one boot.

Write an input receipt with --record on the machine holding both the N-Triples
and the TripleLight base. Use the receipt with --http or --owned afterwards.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import statistics

from measure import BENCH, BOOT, QLEVER, SUITES, digest, run_queries


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def receipt(dataset, source, store):
    require(source.name == dataset + ".nt", "dataset and source filename differ")
    require(not (store / "CURRENT").exists(), "expected an immutable base")
    return dict(dataset=dataset, boot=BOOT.read_text().strip(), input_sha256=digest(source),
                manifest_sha256=digest(store / "MANIFEST"))


def timing(sample):
    timed, warm = sample["timed_ms"], sample["warmup_ms"]
    require(len(warm) == 2 and len(timed) == 5, "expected two warm-ups and five measured requests")
    require(all(math.isfinite(n) and n > 0 for n in warm + timed), "invalid timing")
    median = statistics.median(timed)
    require(median == sample["median_ms"], "median differs from raw samples")
    return median


def summarize(rows):
    pairs = [r for r in rows if r["status"] == "match"]
    summary = dict(requests=len(rows), matched=len(pairs))
    if not pairs or len(pairs) != len(rows):
        return summary
    tl = sum(r["triplelight_ms"] for r in pairs)
    peer = sum(r["peer_ms"] for r in pairs)
    ratios = [r["peer_ms"] / r["triplelight_ms"] for r in pairs]
    return dict(summary, triplelight_ms=tl, peer_ms=peer, ratio_of_sums=peer / tl,
                geometric_mean_ratio=statistics.geometric_mean(ratios),
                triplelight_faster=sum(x > 1 for x in ratios), ties=sum(x == 1 for x in ratios))


def compare(ref, queries, proof, info, peer, mode, label):
    hashes = {name: hashlib.sha256(q.encode()).hexdigest() for name, q in queries}
    require(hashes and hashes == ref["query_sha256"] == info["queries_sha256"], "query text differs")
    require(hashes.keys() == ref["queries"].keys() == peer.keys(), "missing or extra query")
    require(proof["boot"] and proof["boot"] == ref["boot"] == info["boot"], "different boot")
    require(info["dataset"] == proof["dataset"], "different dataset")
    for field in ["input_sha256", "manifest_sha256"]:
        require(re.fullmatch("[0-9a-f]{64}", proof[field]), "invalid receipt digest")
    require(info["input_sha256"] == proof["input_sha256"], "different input bytes")
    require(ref["manifest_sha256"] == proof["manifest_sha256"], "different base")
    require(ref["stats"] and ref["cache_mib"] == 6144, "expected statistics and 6144 MiB cache")
    clear = info.get("clear_before_each_request", False)
    replay = info.get("replay", False)
    if replay:
        require(info["image"] == QLEVER and not clear and info["cache_args"] == [], "invalid replay profile")
    elif "cache_args" in info or info.get("image") == QLEVER:
        require(clear, "QLever must be cleared for this comparison")
    results, first = {}, {}
    for name, qhash in hashes.items():
        row = ref["queries"][name]
        n, answer = row["answer"]
        require(type(n) is int and n >= 0 and re.fullmatch("[0-9a-f]{64}", answer), "bad typed reference")
        for api in ["http", "owned", "ids"]:
            for variant in ["A", "B"]:
                starts = row[api][variant]
                require(len(starts) == 2, "missing TripleLight start")
                for sample in starts:
                    timing(sample)
        tl = statistics.mean(timing(s) for s in row[mode][label])
        prior = first.setdefault(qhash, name)
        require(row["answer"] == ref["queries"][prior]["answer"], "identical text has inconsistent answers")
        observed = peer[name]
        entry = dict(rows=n, duplicate_of=prior if prior != name else None, triplelight_ms=tl)
        if "error" in observed:
            entry.update(status="error", error=observed["error"])
        else:
            if clear:
                require(observed["cache_entries_after_clear"] == [0] * 7, "cache evidence missing or nonzero")
            if replay:
                require(observed["cache_entries_after_clear"] == [] and
                        observed["cache_after_group"]["num-results-unpinned"] >= 0, "missing replay evidence")
            elapsed = timing(observed)
            if observed["rows_sha256"] == row["answer"]:
                entry.update(status="match", peer_ms=elapsed)
            else:
                entry.update(status="mismatch", peer_answer=observed["rows_sha256"])
        results[name] = entry
    rows = list(results.values())
    return dict(mode=mode, replay=replay, triplelight=label, dataset=proof["dataset"], boot=proof["boot"],
                all_requests=summarize(rows),
                distinct_nonempty=summarize([r for r in rows if not r["duplicate_of"] and r["rows"]]),
                queries=results)


def owned(path, reference, load_info):
    obj = json.loads(path.read_text())
    require(obj["engine"] == "oxigraph" and obj["version"] == "0.5.14", "unexpected embedded comparator")
    require(obj["reference_sha256"] == digest(reference), "embedded reference changed")
    require(obj["load_info_sha256"] == digest(load_info), "Oxigraph load information changed")
    info = json.loads(load_info.read_text())
    require(info["version"] == "oxigraph 0.5.14", "unexpected Oxigraph loader")
    require(obj["lock_sha256"] == digest(BENCH / "vldb/oxigraph/Cargo.lock"), "different comparator lock")
    require(obj["query_sha256"] == info["queries_sha256"], "different load suite")
    for field in ["dataset", "boot", "input_sha256"]:
        require(obj[field] == info[field], f"embedded and loaded {field} differ")
    meta = dict(boot=obj["boot"], dataset=obj["dataset"], input_sha256=obj["input_sha256"],
                queries_sha256=obj["query_sha256"])
    rows = {}
    for name, row in obj["queries"].items():
        (sample,) = row["owned"]["O"]
        rows[name] = dict(sample, rows_sha256=row["answer"])
    return meta, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=SUITES)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--load-info", type=Path, help="Oxigraph info-*.json used by the embedded runner")
    parser.add_argument("--label", choices=("A", "B"), default="B")
    targets = parser.add_mutually_exclusive_group(required=True)
    targets.add_argument("--record", nargs=2, metavar=("INPUT", "BASE"), type=Path)
    targets.add_argument("--http", type=Path)
    targets.add_argument("--owned", type=Path)
    args = parser.parse_args()
    if bool(args.owned) != bool(args.load_info):
        parser.error("provide --owned and --load-info together")
    if args.record:
        proof = receipt(args.dataset, *args.record)
        with args.receipt.open("x") as file:
            print(json.dumps(proof, indent=2), file=file)
        return
    if not args.reference:
        parser.error("provide a modes.py report with --reference")
    proof = json.loads(args.receipt.read_text())
    require(proof["dataset"] == args.dataset, "wrong receipt")
    queries = run_queries.load_queries(str(BENCH / SUITES[args.dataset]))
    if args.http:
        meta = args.http.with_name("info-" + args.http.name)
        info = json.loads(meta.read_text())
        samples = json.loads(args.http.read_text())
    else:
        info, samples = owned(args.owned, args.reference, args.load_info)
    report = compare(json.loads(args.reference.read_text()), queries, proof, info, samples,
                     "http" if args.http else "owned", args.label)
    report.update(reference_sha256=digest(args.reference), peer_sha256=digest(args.http or args.owned))
    print(json.dumps(report, indent=2))
    if report["all_requests"]["matched"] != len(queries):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
