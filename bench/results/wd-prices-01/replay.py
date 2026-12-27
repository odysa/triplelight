"""Recompute all 5,760 call assignments and both denominators without an engine."""
from argparse import ArgumentParser
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bid_projection as projection
import bid_report as report
import bid_schema as s
import bid_table as tab


def readme(release, result):
    kinds = {"synthetic": "Synthetic fixture only. These are invented observations.",
             "measured": "Ten WDBench path queries on a 1,253,567,798-triple store."}
    total = result["attempted"]
    matched = result["verified"]
    wrong = result["reference"].get("mismatch", 0)
    unresolved = result["reference"].get("incomplete", 0)
    gate = ("**A completed answer disagreed with V3. All timings are diagnostic only.**"
            if wrong else "This specialist panel alone cannot justify changing a default.")
    figure = "" if release["kind"] == "synthetic" else """![Effect of including query 143 for each interface and cache condition, with all twelve block omissions](prices.svg)

The three rows per panel share observations. Read the [order sensitivity
analysis](sensitivity.md) alongside the [block ratios](contrasts.tsv) and
[per-query sums](cases.tsv). Run `python3 -IB -W error price_plot.py` here to
check the figure or add `--write` to regenerate it from the published clocks.

"""
    return f"""# Native CRJ pricing on two interfaces

{kinds[release["kind"]]} Of {total:,} assigned calls, {matched:,} matched V3,
{wrong:,} disagreed and {unresolved:,} were incomplete. {gate}

[Results](report.md) · [Methods](protocol.md) · [Arms](arms.tsv) · [All 264 comparisons](contrasts.tsv) ·
[By query](cases.tsv) · [Calls missing a match](failures.tsv) · [Sessions](sessions.jsonl)

Each of the four panels compares policy requests on the same query order under
one interface and cache treatment. The primary contrast divides time under unit
delivery bids by time under common subadditive bids, both with meeting enabled
on the trial build. A value above one favors subadditive bidding. Common support
requires all 12 arms to match in all 12 blocks of a panel. Pair-specific support
relaxes this to just the two arms. The separate /143 series requires both arms to
match that query in all 12 blocks. Every individual two-match comparison remains
in the by-query counts even when a complete series is unavailable.

{figure}## Reproduce

Run `bash bench/results/wd-prices-01/check.sh` from the repository root using
Python 3.11 or later. The reader checks every assigned session, the two digests
and the checked-in tables. It needs the two shared helper modules next door in
`wd-rotations-01`. To also write the full report and every 1.5× crossing,
run the following command inside this directory, using a fresh output directory.

```sh
python3 -IB -W error replay.py --out rebuilt \\
  --sessions-sha256 {release["sessions"]} \\
  --report-sha256 {release["report"]}
```

The projection preserves all call and worker outcomes. It excludes the response
terms and their individual hashes. The public calculations trust the previously
assigned typed-bag grades. The [protocol](protocol.md) gives the coverage limits.
"""


def derive(panel, kind, expected):
    s.require(kind in ("synthetic", "measured"), "source label")
    result = report.summarize(panel)
    raw = s.encoded(result)
    s.require(s.digest(raw) == expected, "registered report digest")
    sessions = b"".join(map(s.encoded, panel))
    record = dict(kind=kind, report=expected, sessions=s.digest(sessions))
    tables = {"README.md": readme(record, result), "report.md": tab.markdown(result),
              "cases.tsv": tab.by_case(result), "contrasts.tsv": tab.contrasts(result),
              "failures.tsv": tab.failures(panel), "arms.tsv": tab.arms(panel, result)}
    if kind == "synthetic":
        tables["report.md"] = "**Synthetic fixture only.**\n\n" + tables["report.md"]
    files = {k: v.encode() for k, v in tables.items()}
    files.update({"pins.json": s.encoded(record), "sessions.jsonl": sessions})
    return result, files


def verify(folder, sessions=None, report_hash=None):
    pins = s.decode((folder / "pins.json").read_bytes())
    s.exact(pins, ("kind", "sessions", "report"))
    if sessions is not None:
        s.require(sessions == pins["sessions"], "external session digest")
    if report_hash is not None:
        s.require(report_hash == pins["report"], "external report digest")
    panel = projection.read(folder / "sessions.jsonl", pins["sessions"])
    result, files = derive(panel, pins["kind"], pins["report"])
    for name, content in files.items():
        s.require((folder / name).read_bytes() == content, "changed file " + name)
    return result


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--sessions-sha256")
    cli.add_argument("--report-sha256")
    cli.add_argument("--out", type=Path, help="fresh folder for report.json and tails.tsv")
    opt = cli.parse_args()
    result = verify(HERE, opt.sessions_sha256, opt.report_sha256)
    if opt.out:
        opt.out.mkdir()
        for name, data in (("report.json", s.encoded(result)), ("tails.tsv", tab.tails(result).encode())):
            with (opt.out / name).open("xb") as f:
                f.write(data)
    wrong = result["reference"].get("mismatch", 0)
    print(f"{result['sessions']} sessions, {result['attempted']} calls, "
          f"{result['verified']} matches, {wrong} mismatches")
    return 2 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())
