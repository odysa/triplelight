# Verified throughput on the WDBench ten-query panel

![Baseline matched 63 of 70 attempts in each column at 0.085–0.086 verified queries per second. The six alternatives each matched 70 of 70 at 0.375–0.489 per second.](throughput.svg)

For each policy and column, divide the number of V3 matches by the total elapsed
seconds across seven sessions. The timing includes all 28 baseline timeouts on
`c2rpqs/143` and excludes the residency checks. For cold Rust IDs, baseline returned
63 matches in 742.903355388 seconds, or 0.085 per second. Repeat starts a fresh
process without evicting pages after the cold run.

Each successful `c2rpqs/143` answer had 709,993 rows. The other nine queries together
returned 22,082. Time outside the supervisor’s query exchanges ranged from 1.9% to
2.8% of baseline session time and from 48.2% to 58.0% for the alternatives. That
remainder includes startup, answer checking and shutdown. Their individual costs
are unknown.

The [paired latency comparisons](report.md) use the nine queries for which every
policy matched V3 in all seven blocks. On cold Rust IDs the geometric mean of
heuristic time divided by meeting time was 1.002 for those nine and
[0.988 for all ten](sensitivity.tsv). These queries describe one selected path workload.

Run with Python 3.10 or later in this directory. The first command checks the
[pinned sessions](sessions.jsonl) and figure. The table gives exact elapsed and
exchange nanoseconds. Use `--write` to regenerate the SVG. Replay trusts the recorded grades.

```sh
python3 -IB throughput.py
python3 -IB throughput.py --table
python3 -IB test_throughput.py
```
