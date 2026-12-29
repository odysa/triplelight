#!/usr/bin/env python3
"""Offline receipt and answer replay. Requires only the adjacent guarded fixture module."""
import argparse
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contrasts
import evidence as e
import oracle


DISPLAY = ("ratios", "keys", "latency", "references", "strata", "losses", "block_losses",
           "workers", "worker_ratios")


def verify_report(index, data):
    report = e.load("report.json")
    assert set(report) == {k + ".tsv" for k in data if k not in ("references", "strata")} | {
        "summary.json", "errors.json"}
    observed = Counter(r["observed_action"] for r in data["diagnostic"])
    summary = dict(
        study=index["study"], timed_calls=len(data["timed"]), workers=len(data["workers"]),
        diagnostic_responses=len(data["diagnostic"]), diagnostic_routes=dict(observed),
        primary=[r for r in data["ratios"] if r["section"] == "random" and r["pair"] == "RA"],
        slower_calls=len(data["losses"]), slower_blocks=len(data["block_losses"]),
        peak_bytes=max(r["peak_bytes"] for r in data["workers"]), source=index["source"],
        pins={k: index["pins"][k] for k in ("plan", "diagnostic", "timed")},
        caveat="Synthetic, repeated shapes. Sham S repeats R. Timed routes are predictions, verified separately.",
    )
    # The only removed summary field is the boot identifier.
    assert oracle.pack(summary) == (oracle.MEASUREMENTS / "summary.json").read_bytes()
    assert oracle.digest(oracle.pack(index["stage_errors"]["report"])) == report["errors.json"]
    files = {k + ".tsv": e.tsv(rows) for k, rows in data.items()}
    # Worker digests apply after removing process IDs and absolute start clocks.
    for name, pin in (report | index["report_worker_sha256"]).items():
        if name.endswith(".tsv"):
            assert oracle.digest(files[name]) == pin, name
    return files


def run(source):
    index = e.admit()
    refs = oracle.reconstruct(source, index)
    data = e.verify(index, refs, *e.receipts())
    data.update(contrasts.compare(data))
    data["references"] = oracle.references(refs)
    files = verify_report(index, data)
    return data, files


def describe(data):
    print("Checked 73,976 graph triples, 12 full ARQ commitments, 179,577 occurrences, 36 pages.")
    print("432 diagnostic and 3,456 timed receipts verified across 78 processes.")
    print("Elapsed ratios by API and sweep. Smaller favors the numerator.")
    print("api  sweep   panel      R/A GM   S/A GM   S/R GM   R/A sum   R/A fallback losses")
    for i in range(0, len(data["ratios"]), 3):
        ra, sa, sr = data["ratios"][i:i+3]
        group = ra["api"], ra["sweep"], ra["section"]
        strata = {r["stratum"]: r for r in data["strata"]
                  if (r["api"], r["sweep"], r["section"]) == group and r["pair"] == "RA"}
        print(f"{group[0]:4} {group[1]:5}   {group[2]:6}   {ra['gm']:.6f} {sa['gm']:.6f} "
              f"{sr['gm']:.6f}  {strata['all']['total_ratio']:.6f}   {strata['fallback']['losses']:2}/12")
    for key in ("losses", "block_losses"):
        counts = Counter(r["pair"] for r in data[key])
        print(f"{key} " + " ".join(f"{pair}={counts[pair]}" for pair in contrasts.PAIRS))


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=oracle.GUARDED,
                        help="directory of the earlier guarded/source fixture kit")
    parser.add_argument("--out", type=Path, help="optional fresh directory for all fourteen TSV tables")
    return parser.parse_args()


def main():
    args = arguments()
    data, files = run(args.source)
    for name in DISPLAY:
        filename = name + ".tsv"
        assert files[filename] == (oracle.ROOT / "tables" / filename).read_bytes(), name
    describe(data)
    if args.out:
        args.out.mkdir()
        for filename, body in files.items():
            with (args.out / filename).open("xb") as f:
                f.write(body)


if __name__ == "__main__":
    main()
