# Native CRJ pricing on two interfaces

Ten WDBench path queries on a 1,253,567,798-triple store. Of 5,760 assigned calls, 5,712 matched V3,
0 disagreed and 48 were incomplete. This specialist panel alone cannot justify changing a default.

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

![Effect of including query 143 for each interface and cache condition, with all twelve block omissions](prices.svg)

The three rows per panel share observations. Read the [order sensitivity
analysis](sensitivity.md) alongside the [block ratios](contrasts.tsv) and
[per-query sums](cases.tsv). Run `python3 -IB -W error price_plot.py` here to
check the figure or add `--write` to regenerate it from the published clocks.

## Reproduce

Run `bash bench/results/wd-prices-01/check.sh` from the repository root using
Python 3.11 or later. The reader checks every assigned session, the two digests
and the checked-in tables. It needs the two shared helper modules next door in
`wd-rotations-01`. To also write the full report and every 1.5× crossing,
run the following command inside this directory, using a fresh output directory.

```sh
python3 -IB -W error replay.py --out rebuilt \
  --sessions-sha256 aaf89f22fdda49dc29d61a20d62c5846bb0545c0036201f24d6618224bd7e3f5 \
  --report-sha256 ba0461cfee6badacbee7cf729d16f5fed57417ff2ee6a42d8228c532daf1a5d6
```

The projection preserves all call and worker outcomes. It excludes the response
terms and their individual hashes. The public calculations trust the previously
assigned typed-bag grades. The [protocol](protocol.md) gives the coverage limits.
