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
import explore


EXTRA = ("references", "matrix", "history", "sensitivity")
DISPLAY = ("ratios", "keys", "latency", "losses", "block_losses", "prior", "matched",
           "workers", "diagnostic_workers", "worker_ratios", *EXTRA)


def verify_report(index, data):
    report = e.load("report.json")
    assert set(report) == {k + ".tsv" for k in data if k not in EXTRA} | {
        "summary.json", "errors.json"}
    observed = Counter(r["observed_action"] for r in data["diagnostic"])
    summary = dict(
        study=index["study"], timed_calls=len(data["timed"]), workers=len(data["workers"]),
        diagnostic_responses=len(data["diagnostic"]), diagnostic_routes=dict(observed),
        **contrasts.decision(data),
        slower_calls=len(data["losses"]), slower_blocks=len(data["block_losses"]),
        peak_bytes=max(r["peak_bytes"] for r in data["workers"]), source=index["source"],
        pins={k: index["pins"][k] for k in ("plan", "diagnostic", "timed")},
        caveat="Synthetic, repeated shapes. Sham S repeats C. Timed routes are predictions, verified separately.",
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
    refs, responses = oracle.reconstruct(source, index)
    data = e.verify(index, refs, *e.receipts())
    data.update(contrasts.compare(data))
    data["references"] = oracle.references(refs, responses)
    data["matrix"] = list(explore.matrix(data))
    data["history"] = list(explore.history(data["matrix"]))
    data["sensitivity"] = list(explore.sensitivity(data))
    files = verify_report(index, data)
    return data, files


def describe(data):
    print("Checked 73,976 triples, 179,577 full answer occurrences and all 68 ARQ pages (14,925 rows).")
    print("Verified 1,088 diagnostics and 9,216 timed responses from 104 workers.")
    result = contrasts.decision(data)
    print("Registered fresh C/R directional criterion =", result["meets_directional_target"])
    print("api  sweep   panel      C/R GM   C/A GM   R/A GM   S/R GM   S/A GM   S/C GM   C/R sum")
    for i in range(0, len(data["ratios"]), len(contrasts.PAIRS)):
        group = data["ratios"][i:i+len(contrasts.PAIRS)]
        cr = group[0]
        values = " ".join(f"{r['gm']:.6f}" for r in group)
        print(f"{cr['api']:4} {cr['sweep']:5}   {cr['section']:6}   {values}  {cr['pooled_total']:.6f}")
    for key in ("losses", "block_losses"):
        counts = Counter(r["pair"] for r in data[key])
        print(f"{key} " + " ".join(f"{pair}={counts[pair]}" for pair in contrasts.PAIRS))
    for key in ("unchanged_flags", "sham_flags", "pooled_p99_flags"):
        print(key, result[key])


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--guarded", "--source", dest="source", type=Path, default=oracle.GUARDED,
                        help="directory of the earlier guarded/source fixture kit")
    parser.add_argument("--out", type=Path, help="optional fresh directory for all eighteen TSV tables")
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
